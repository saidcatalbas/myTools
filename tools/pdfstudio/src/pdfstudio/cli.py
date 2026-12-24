"""Dual-mode CLI + Desktop GUI + Windows Open-With entry point for PDFStudio."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import pymupdf as fitz
import typer
from rich.console import Console
from rich.table import Table

from mytools_common.launcher import launch_desktop_app

from . import __version__
from .engine import PdfStudioEngine
from .security import audit_pdf_security, sanitize_pdf_document

console = Console()

app = typer.Typer(
    name="pdfstudio",
    help="PDFStudio — Güvenli Yerel PDF Okuyucu ve Editör (GUI + CLI + Windows Birlikte Aç).",
    no_args_is_help=False,
    rich_markup_mode="rich",
)


def launch_pdfstudio_gui(
    initial_file: Optional[str | Path] = None,
    *,
    port: int = 0,
    browser: bool = False,
    no_open: bool = False,
    hide_console: bool = True,
) -> None:
    from .web import create_app

    web_app, auth, engine = create_app(initial_file=initial_file)
    try:
        launch_desktop_app(
            web_app,
            title="PDFStudio — Güvenli PDF Okuyucu ve Editör",
            port=port,
            open_browser=not no_open,
            use_app_window=not browser,
            width=1440,
            height=920,
            hide_console_on_double_click=hide_console,
            initial_path=f"/auth/{auth.bootstrap_token}",
        )
    finally:
        engine.cleanup()


@app.callback(invoke_without_command=True)
def default_entry(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-v", help="Sürüm bilgisini göster"),
) -> None:
    if version:
        typer.echo(f"PDFStudio {__version__}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        launch_pdfstudio_gui()


@app.command("ui")
def cmd_ui(
    file: Optional[Path] = typer.Argument(None, help="Açılışta yüklenecek PDF dosyası (isteğe bağlı)"),
    port: int = typer.Option(0, "--port", "-p"),
    browser: bool = typer.Option(False, "--browser"),
    no_open: bool = typer.Option(False, "--no-open"),
) -> None:
    """PDFStudio masaüstü okuyucu ve editör arayüzünü açar."""
    launch_pdfstudio_gui(initial_file=file, port=port, browser=browser, no_open=no_open, hide_console=False)


@app.command("open")
def cmd_open(file: Path = typer.Argument(..., help="PDFStudio arayüzünde açılacak PDF")) -> None:
    """Belirtilen PDF dosyasını doğrudan PDFStudio editöründe açar."""
    launch_pdfstudio_gui(initial_file=file, hide_console=False)


@app.command("audit")
def cmd_audit(
    file: Path = typer.Argument(..., help="Güvenlik denetimi yapılacak PDF"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF içindeki gömülü JavaScript, otomatik eylem, gizli ek ve metadata izlerini tarar."""
    res = audit_pdf_security(file)
    if json_out:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
        return
    risk_color = {"clean": "green", "low": "cyan", "medium": "yellow", "high": "red", "locked": "magenta"}.get(res["risk_level"], "white")
    console.print(f"[bold]PDF Güvenlik Denetimi:[/bold] {file.name} — Risk: [{risk_color}]{res['risk_level'].upper()}[/{risk_color}]")
    if not res["findings"]:
        console.print("[green]✓ Şüpheli aktif içerik veya metadata izi bulunamadı.[/green]")
        return
    t = Table()
    t.add_column("Seviye", width=10)
    t.add_column("Kategori", style="bold")
    t.add_column("Detay")
    for f in res["findings"]:
        t.add_row(f["severity"].upper(), f["category"], f["detail"])
    console.print(t)


@app.command("sanitize")
def cmd_sanitize(
    file: Path = typer.Argument(..., help="Temizlenecek PDF"),
    output: Path = typer.Option(..., "-o", "--output", help="Temizlenmiş çıktı PDF"),
    strip_links: bool = typer.Option(False, "--strip-links", help="Harici URL bağlantılarını da kaldır"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF'teki JavaScript, otomatik eylemler, gömülü ekler ve tüm metadata/XMP izlerini kalıcı temizler."""
    with fitz.open(file) as doc:
        res = sanitize_pdf_document(doc, strip_links=strip_links)
        output.parent.mkdir(parents=True, exist_ok=True)
        doc.save(output, garbage=4, deflate=True, clean=True)
    res["output"] = str(output)
    if json_out:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        console.print(f"[bold green]✓ PDF Güvenle Temizlendi:[/bold green] {output} (Yeni risk: {res['post_audit']['risk_level'].upper()})")


@app.command("redact")
def cmd_redact_text(
    file: Path = typer.Argument(..., help="Sansürlenecek PDF"),
    pattern: str = typer.Option(..., "-q", "--text", help="Belge genelinde kalıcı olarak silinecek/karartılacak metin"),
    output: Path = typer.Option(..., "-o", "--output"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Belirtilen metni PDF içindeki tüm sayfalardan kalıcı redaksiyonla yok eder (kopyalanamaz)."""
    hits = 0
    with fitz.open(file) as doc:
        for page in doc:
            for rect in page.search_for(pattern):
                page.add_redact_annot(rect, fill=(0, 0, 0))
                hits += 1
            if hits:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
        output.parent.mkdir(parents=True, exist_ok=True)
        doc.save(output, garbage=4, deflate=True, clean=True)
    res = {"output": str(output), "redacted_matches": hits}
    if json_out:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        console.print(f"[bold green]✓ {hits} eşleşme kalıcı olarak sansürlendi:[/bold green] {output}")


@app.command("replace")
def cmd_replace_text(
    file: Path = typer.Argument(..., help="Düzenlenecek PDF dosyası"),
    find: str = typer.Option(..., "-f", "--find", help="Değiştirilecek mevcut metin"),
    replace: str = typer.Option(..., "-r", "--replace", help="Yeni metin"),
    output: Path = typer.Option(..., "-o", "--output", help="Kaydedilecek PDF dosyası"),
    page: Optional[int] = typer.Option(None, "-p", "--page", help="Sadece belirli sayfa (boşsa tüm belge)"),
    case_sensitive: bool = typer.Option(False, "--case-sensitive"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF içindeki mevcut metni orijinal font boyutu, rengi ve arka planını koruyarak değiştirir."""
    eng = PdfStudioEngine()
    try:
        info = eng.open_path(file)
        res = eng.find_and_replace_text(
            info["doc_id"], find, replace, page_num=page, case_sensitive=case_sensitive
        )
        eng.save_to_disk(info["doc_id"], target_path=output)
        out = {"output": str(output), "replaced_count": res["replaced_count"], "pages_affected": res["pages_affected"]}
        if json_out:
            typer.echo(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            console.print(f"[bold green]✓ {res['replaced_count']} metin değiştirildi ({res['pages_affected']} sayfa):[/bold green] {output}")
    finally:
        eng.cleanup()


@app.command("info")
def cmd_info(file: Path, json_out: bool = typer.Option(False, "--json")) -> None:
    """PDF sayfa sayısı, form alanları ve temel bilgiler."""
    eng = PdfStudioEngine()
    try:
        info = eng.open_path(file)
        if json_out:
            typer.echo(json.dumps(info, indent=2, ensure_ascii=False))
        else:
            console.print(f"[bold]{info['name']}[/bold] — {info['page_count']} sayfa | Form alanı: {info['forms_count']} | Şifreli: {info['encrypted']}")
    finally:
        eng.cleanup()


@app.command("compress")
def cmd_compress(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    level: str = typer.Option("balanced", "-l", "--level", help="low | balanced | max"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF boyutunu küçültür."""
    eng = PdfStudioEngine()
    try:
        info = eng.open_path(file)
        res = eng.compress_in_place(info["doc_id"], level=level)
        eng.save_to_disk(info["doc_id"], target_path=output)
        out_res = {"output": str(output), "saved_percent": res["saved_percent"], "after_bytes": res["after_bytes"]}
        if json_out:
            typer.echo(json.dumps(out_res, indent=2, ensure_ascii=False))
        else:
            console.print(f"[bold green]✓ Sıkıştırıldı (%{res['saved_percent']} tasarruf):[/bold green] {output}")
    finally:
        eng.cleanup()


@app.command("protect")
def cmd_protect(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    password: str = typer.Option(..., "-p", "--password"),
) -> None:
    """PDF'i AES-256 parola ile korur."""
    eng = PdfStudioEngine()
    try:
        info = eng.open_path(file)
        eng.save_to_disk(info["doc_id"], target_path=output, password=password)
        console.print(f"[bold green]✓ AES-256 ile şifrelendi:[/bold green] {output}")
    finally:
        eng.cleanup()


@app.command("text")
def cmd_text(
    file: Path,
    page: Optional[int] = typer.Option(None, "-p", "--page"),
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
) -> None:
    """PDF metnini çıkarır."""
    eng = PdfStudioEngine()
    try:
        info = eng.open_path(file)
        res = eng.get_page_text(info["doc_id"], page_num=page)
        if output:
            output.write_text(res["text"], encoding="utf-8")
            console.print(f"[green]✓ Kaydedildi:[/green] {output}")
        else:
            typer.echo(res["text"])
    finally:
        eng.cleanup()


def main() -> None:
    # Support Windows "Open With" / dragging a .pdf onto pdfstudio.exe / `pdfstudio dosya.pdf`
    if len(sys.argv) == 2 and not sys.argv[1].startswith("-") and sys.argv[1].lower().endswith(".pdf"):
        candidate = Path(sys.argv[1])
        if candidate.is_file():
            launch_pdfstudio_gui(initial_file=candidate)
            return
    app()
