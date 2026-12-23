"""Full Typer + Rich CLI for BriefCast Audio/Video/Meeting Summarizer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from mytools_common.launcher import launch_desktop_app
from mytools_common.text_utils import format_duration

from . import __version__
from .history import BriefHistory, save_brief_to_mindvault
from .summarizer import TEMPLATES, check_providers, summarize_transcript
from .transcriber import (
    AVAILABLE_WHISPER_MODELS,
    export_transcript_srt,
    export_transcript_vtt,
    ingest_youtube,
    transcribe_media,
)

console = Console()

app = typer.Typer(
    name="briefcast",
    help="BriefCast — Ses / Video / Toplantı Transkripsiyon ve Özetleyici (GUI + CLI). Argümansız çalıştırıldığında masaüstü arayüzü açılır.",
    no_args_is_help=False,
    rich_markup_mode="rich",
)


@app.callback(invoke_without_command=True)
def default_entry(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-v", help="Sürüm bilgisi"),
) -> None:
    if version:
        typer.echo(f"BriefCast {__version__}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        from .web import create_app

        launch_desktop_app(create_app(), title="BriefCast — Ses / Video / Toplantı Özetleyici")


@app.command("ui")
def cmd_ui(
    port: int = typer.Option(0, "--port", "-p"),
    browser: bool = typer.Option(False, "--browser"),
    no_open: bool = typer.Option(False, "--no-open"),
) -> None:
    """BriefCast masaüstü grafik arayüzünü başlatır."""
    from .web import create_app

    launch_desktop_app(
        create_app(),
        title="BriefCast — Ses / Video / Toplantı Özetleyici",
        port=port,
        open_browser=not no_open,
        use_app_window=not browser,
        hide_console_on_double_click=False,
    )


@app.command("transcribe")
def cmd_transcribe(
    file: Path = typer.Argument(..., help="Ses, video veya altyazı dosyası"),
    model: str = typer.Option("small", "-m", "--model", help="tiny | base | small | medium | large-v3-turbo"),
    lang: str = typer.Option("auto", "-l", "--lang", help="Dil kodu (tr, en, auto)"),
    fmt: str = typer.Option("txt", "-f", "--format", help="txt | srt | vtt | json"),
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
) -> None:
    """Ses veya videoyu yerel Whisper ile yazıya döker."""
    def _cb(msg: str, pct: float) -> None:
        console.print(f"[dim][{pct:5.1f}%] {msg}[/dim]")

    res = transcribe_media(file, model_size=model, language=lang, progress_cb=_cb)
    fmt_l = fmt.lower()
    if fmt_l == "srt":
        out_text = export_transcript_srt(res["segments"])
    elif fmt_l == "vtt":
        out_text = export_transcript_vtt(res["segments"])
    elif fmt_l == "json":
        out_text = json.dumps(res, indent=2, ensure_ascii=False)
    else:
        out_text = res["text"]

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(out_text, encoding="utf-8")
        console.print(f"[bold green]✓ Kaydedildi:[/bold green] {output}")
    else:
        typer.echo(out_text)


@app.command("summarize")
def cmd_summarize(
    file: Path = typer.Argument(..., help="Ses, video, .srt, .vtt veya .txt dosyası"),
    template: str = typer.Option("meeting", "-t", "--template", help="meeting | lecture | video | tldr"),
    provider: str = typer.Option("auto", "-p", "--provider", help="auto | ollama | gemini | openai | groq | offline"),
    model: str = typer.Option("small", "-m", "--model", help="Whisper modeli"),
    lang: str = typer.Option("auto", "-l", "--lang"),
    instruction: str = typer.Option("", "--instruction", help="Ek özetleme talimatı"),
    output: Optional[Path] = typer.Option(None, "-o", "--output", help="Markdown çıktı dosyası"),
    save_to_vault: bool = typer.Option(False, "--save-to-vault", help="Özeti doğrudan MindVault'a kaydet"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Ses, video veya metin dosyasını transkript edip yapılandırılmış özet çıkarır."""
    def _cb(msg: str, pct: float) -> None:
        if not json_out:
            console.print(f"[dim][{pct:5.1f}%] {msg}[/dim]")

    tr = transcribe_media(file, model_size=model, language=lang, progress_cb=_cb)
    sm = summarize_transcript(
        tr["text"],
        segments=tr["segments"],
        template=template,
        provider=provider,
        title=file.stem,
        custom_instruction=instruction,
    )
    merged = {**tr, **sm, "title": file.stem}
    saved = BriefHistory().save_session(merged)
    if save_to_vault:
        saved["vault_sync"] = save_brief_to_mindvault(saved)

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(saved["summary_markdown"], encoding="utf-8")

    if json_out:
        typer.echo(json.dumps(saved, indent=2, ensure_ascii=False))
    else:
        console.print(f"\n[bold green]✓ Özet Hazır[/bold green] (Motor: {saved['provider_used']})\n")
        console.print(Markdown(saved["summary_markdown"]))
        if save_to_vault:
            console.print(f"\n[cyan]MindVault'a kaydedildi: #{saved['vault_sync']['vault_item_id']}[/cyan]")


@app.command("youtube")
def cmd_youtube(
    url: str = typer.Argument(..., help="YouTube veya web video bağlantısı"),
    template: str = typer.Option("video", "-t", "--template"),
    provider: str = typer.Option("auto", "-p", "--provider"),
    model: str = typer.Option("small", "-m", "--model"),
    lang: str = typer.Option("auto", "-l", "--lang"),
    no_subtitles: bool = typer.Option(False, "--no-subtitles", help="Altyazı yerine doğrudan Whisper kullan"),
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
    save_to_vault: bool = typer.Option(False, "--save-to-vault"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """YouTube videosundan altyazı veya ses çekip özet çıkarır."""
    def _cb(msg: str, pct: float) -> None:
        if not json_out:
            console.print(f"[dim][{pct:5.1f}%] {msg}[/dim]")

    tr = ingest_youtube(url, prefer_subtitles=not no_subtitles, model_size=model, language=lang, progress_cb=_cb)
    sm = summarize_transcript(tr["text"], segments=tr["segments"], template=template, provider=provider, title=tr["title"])
    saved = BriefHistory().save_session({**tr, **sm})
    if save_to_vault:
        saved["vault_sync"] = save_brief_to_mindvault(saved)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(saved["summary_markdown"], encoding="utf-8")
    if json_out:
        typer.echo(json.dumps(saved, indent=2, ensure_ascii=False))
    else:
        console.print(Markdown(saved["summary_markdown"]))


@app.command("providers")
def cmd_providers(json_out: bool = typer.Option(False, "--json")) -> None:
    """Kullanılabilir özetleme motorlarını ve Whisper modellerini gösterir."""
    info = {"providers": check_providers(), "whisper_models": AVAILABLE_WHISPER_MODELS, "templates": list(TEMPLATES.keys())}
    if json_out:
        typer.echo(json.dumps(info, indent=2, ensure_ascii=False))
        return
    t = Table(title="BriefCast Özetleme Sağlayıcıları")
    t.add_column("Motor", style="cyan")
    t.add_column("Durum")
    t.add_column("Detay")
    for k, v in info["providers"].items():
        status = "[green]Hazır[/green]" if v.get("available") else "[dim]Yapılandırılmamış[/dim]"
        detail = ", ".join(v.get("models", [])) or str(v.get("model") or v.get("label") or "")
        t.add_row(k, status, detail)
    console.print(t)


@app.command("history")
def cmd_history(limit: int = typer.Option(20, "-n", "--limit"), json_out: bool = typer.Option(False, "--json")) -> None:
    """İşlenmiş oturum geçmişini listeler."""
    items = BriefHistory().list_sessions(limit=limit)
    if json_out:
        typer.echo(json.dumps(items, indent=2, ensure_ascii=False))
        return
    t = Table(title="BriefCast Geçmişi")
    t.add_column("ID", style="cyan", width=5)
    t.add_column("Başlık", style="bold")
    t.add_column("Süre", width=8)
    t.add_column("Şablon", width=10)
    t.add_column("Motor")
    t.add_column("Tarih", width=19)
    for s in items:
        t.add_row(str(s["id"]), s["title"], format_duration(s["duration_sec"]), s["template"], s["provider_used"], s["created_at"])
    console.print(t)


def main() -> None:
    app()
