"""Full Typer + Rich CLI for MindVault Personal Knowledge Archive."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from mytools_common.launcher import launch_desktop_app

from . import __version__
from .ingest import (
    clip_url,
    export_vault_json,
    export_vault_markdown,
    import_browser_bookmarks_html,
    import_file,
    import_folder,
)
from .qa import ask_vault
from .store import VaultStore

console = Console()

app = typer.Typer(
    name="mindvault",
    help="MindVault — Kişisel Bilgi Arşivi (GUI + CLI). Argümansız çalıştırıldığında masaüstü arayüzü açılır.",
    no_args_is_help=False,
    rich_markup_mode="rich",
)


def _store(db: Optional[Path]) -> VaultStore:
    return VaultStore(db_path=db)


def _split_tags(tags: Optional[str]) -> list[str]:
    if not tags:
        return []
    return [t.strip() for t in tags.split(",") if t.strip()]


@app.callback(invoke_without_command=True)
def default_entry(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-v", help="Sürüm bilgisi"),
) -> None:
    if version:
        typer.echo(f"MindVault {__version__}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        from .web import create_app

        launch_desktop_app(create_app(), title="MindVault — Kişisel Bilgi Arşivi")


@app.command("ui")
def cmd_ui(
    port: int = typer.Option(0, "--port", "-p"),
    db: Optional[Path] = typer.Option(None, "--db", help="Özel SQLite veritabanı yolu"),
    browser: bool = typer.Option(False, "--browser"),
    no_open: bool = typer.Option(False, "--no-open"),
) -> None:
    """MindVault masaüstü grafik arayüzünü başlatır."""
    from .web import create_app

    launch_desktop_app(
        create_app(db_path=db),
        title="MindVault — Kişisel Bilgi Arşivi",
        port=port,
        open_browser=not no_open,
        use_app_window=not browser,
        hide_console_on_double_click=False,
    )


@app.command("add")
def cmd_add(
    title: str = typer.Argument(..., help="Kayıt başlığı"),
    body: str = typer.Option("", "-b", "--body", help="Markdown içerik"),
    body_file: Optional[Path] = typer.Option(None, "-f", "--file", help="İçeriği dosyadan oku"),
    item_type: str = typer.Option("note", "-t", "--type", help="note | bookmark | document | snippet | meeting"),
    collection: str = typer.Option("Genel", "-c", "--collection"),
    tags: Optional[str] = typer.Option(None, "--tags", help="Virgülle ayrılmış etiketler"),
    url: str = typer.Option("", "--url"),
    pin: bool = typer.Option(False, "--pin"),
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Arşive yeni not, snippet veya kayıt ekler."""
    content = body_file.read_text(encoding="utf-8") if body_file else body
    item = _store(db).create_item(
        title=title,
        content=content,
        item_type=item_type,
        collection=collection,
        tags=_split_tags(tags),
        source_url=url,
        pinned=pin,
    )
    if json_out:
        typer.echo(json.dumps(item, indent=2, ensure_ascii=False))
    else:
        console.print(f"[bold green]✓ Kaydedildi[/bold green] #{item['id']} — {item['title']} ({item['collection']})")


@app.command("clip")
def cmd_clip(
    url: str = typer.Argument(..., help="Arşivlenecek web sayfası URL'si"),
    collection: str = typer.Option("Web Arşivi", "-c", "--collection"),
    tags: Optional[str] = typer.Option(None, "--tags"),
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Web sayfasını temiz metne çevirerek çevrimdışı arşivler."""
    item = clip_url(_store(db), url, collection=collection, tags=_split_tags(tags))
    if json_out:
        typer.echo(json.dumps(item, indent=2, ensure_ascii=False))
    else:
        console.print(f"[bold green]✓ Arşivlendi[/bold green] #{item['id']} — {item['title']}")


@app.command("import")
def cmd_import(
    target: Path = typer.Argument(..., help="PDF, DOCX, Markdown, kod dosyası, yer imleri HTML veya klasör"),
    collection: Optional[str] = typer.Option(None, "-c", "--collection"),
    tags: Optional[str] = typer.Option(None, "--tags"),
    recursive: bool = typer.Option(True, "--recursive/--no-recursive"),
    bookmarks: bool = typer.Option(False, "--bookmarks", help="Tarayıcı yer imleri HTML dosyası olarak içe aktar"),
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Dosya veya klasörü tam metin aramaya indeksleyerek içeri aktarır."""
    store = _store(db)
    if bookmarks:
        res: Any = import_browser_bookmarks_html(store, target, collection=collection or "Yer İmleri")
    elif target.is_dir():
        res = import_folder(store, target, collection=collection, tags=_split_tags(tags), recursive=recursive)
    else:
        res = import_file(store, target, collection=collection or "Belgeler", tags=_split_tags(tags))
    if json_out:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        console.print(f"[bold green]✓ İçe aktarma tamamlandı:[/bold green] {res if isinstance(res, dict) and 'imported_count' in res else res.get('title', res)}")


@app.command("search")
def cmd_search(
    query: str = typer.Argument(..., help="Arama sorgusu (Türkçe karakter duyarlı + anlamsal hibrit)"),
    item_type: Optional[str] = typer.Option(None, "-t", "--type"),
    collection: Optional[str] = typer.Option(None, "-c", "--collection"),
    tag: Optional[str] = typer.Option(None, "--tag"),
    limit: int = typer.Option(20, "-n", "--limit"),
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Arşiv içinde FTS5 + anlamsal hibrit arama yapar."""
    items = _store(db).search(query, item_type=item_type, collection=collection, tag=tag, limit=limit)
    if json_out:
        typer.echo(json.dumps(items, indent=2, ensure_ascii=False))
        return
    t = Table(title=f"Arama Sonuçları: '{query}' ({len(items)})")
    t.add_column("ID", style="cyan", width=6)
    t.add_column("Tür", width=10)
    t.add_column("Başlık", style="bold")
    t.add_column("Koleksiyon")
    t.add_column("Etiketler", style="green")
    for i in items:
        t.add_row(str(i["id"]), i["item_type"], i["title"], i["collection"], ", ".join(f"#{x}" for x in i["tags"]))
    console.print(t)


@app.command("list")
def cmd_list(
    item_type: Optional[str] = typer.Option(None, "-t", "--type"),
    collection: Optional[str] = typer.Option(None, "-c", "--collection"),
    tag: Optional[str] = typer.Option(None, "--tag"),
    limit: int = typer.Option(30, "-n", "--limit"),
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Arşivdeki kayıtları listeler."""
    items = _store(db).list_items(item_type=item_type, collection=collection, tag=tag, limit=limit)
    if json_out:
        typer.echo(json.dumps(items, indent=2, ensure_ascii=False))
        return
    t = Table(title=f"MindVault Kayıtları ({len(items)})")
    t.add_column("ID", style="cyan", width=6)
    t.add_column("Tür", width=10)
    t.add_column("Başlık", style="bold")
    t.add_column("Koleksiyon")
    t.add_column("Güncelleme", width=19)
    for i in items:
        t.add_row(str(i["id"]), i["item_type"], i["title"], i["collection"], i["updated_at"])
    console.print(t)


@app.command("show")
def cmd_show(
    item_id: int,
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Belirli bir kaydın tüm içeriğini ve bağlantılarını gösterir."""
    item = _store(db).get_item(item_id)
    if not item:
        console.print(f"[red]Kayıt bulunamadı: #{item_id}[/red]")
        raise typer.Exit(1)
    if json_out:
        typer.echo(json.dumps(item, indent=2, ensure_ascii=False))
        return
    console.print(f"[bold cyan]#{item['id']} {item['title']}[/bold cyan]  ({item['item_type']} | {item['collection']})")
    if item["tags"]:
        console.print("Etiketler: " + " ".join(f"[green]#{t}[/green]" for t in item["tags"]))
    console.print()
    console.print(Markdown(item["content"] or ""))


@app.command("delete")
def cmd_delete(item_id: int, db: Optional[Path] = typer.Option(None, "--db")) -> None:
    """Kaydı arşivden siler."""
    ok = _store(db).delete_item(item_id)
    if not ok:
        console.print(f"[red]Kayıt bulunamadı: #{item_id}[/red]")
        raise typer.Exit(1)
    console.print(f"[green]✓ #{item_id} silindi.[/green]")


@app.command("ask")
def cmd_ask(
    question: str = typer.Argument(..., help="Arşivine sormak istediğin soru"),
    provider: str = typer.Option("auto", "-p", "--provider", help="auto | ollama | gemini | openai | offline"),
    top_k: int = typer.Option(5, "-k", "--top-k"),
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Kişisel arşivine dayanarak kaynak göstererek soru cevaplar."""
    res = ask_vault(_store(db), question, provider=provider, top_k=top_k)
    if json_out:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
        return
    console.print(f"[dim]Motor: {res['provider_used']}[/dim]\n")
    console.print(Markdown(res["answer"]))


@app.command("export")
def cmd_export(
    output: Path = typer.Argument(..., help="Markdown için klasör veya JSON için .json dosya yolu"),
    fmt: str = typer.Option("markdown", "-f", "--format", help="markdown | json"),
    db: Optional[Path] = typer.Option(None, "--db"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Tüm arşivi Obsidian uyumlu Markdown klasörüne veya JSON yedeğine aktarır."""
    store = _store(db)
    res = export_vault_json(store, output) if fmt == "json" or output.suffix.lower() == ".json" else export_vault_markdown(store, output)
    if json_out:
        typer.echo(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        console.print(f"[bold green]✓ Dışa aktarıldı:[/bold green] {res}")


@app.command("stats")
def cmd_stats(db: Optional[Path] = typer.Option(None, "--db"), json_out: bool = typer.Option(False, "--json")) -> None:
    """Arşiv istatistiklerini gösterir."""
    s = _store(db).stats()
    if json_out:
        typer.echo(json.dumps(s, indent=2, ensure_ascii=False))
    else:
        console.print(f"[bold]MindVault[/bold] — {s['total_items']} kayıt ({s['db_path']})")
        console.print(f"Türler: {s['by_type']}")


def main() -> None:
    app()
