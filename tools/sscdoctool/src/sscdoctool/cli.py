"""Unified CLI + Windowless Desktop GUI + Windows Open-With entry point for sscDocTool."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz
import typer
from rich.console import Console
from rich.table import Table

from mytools_common.launcher import launch_desktop_app
from mytools_common.text_utils import format_size

from . import __version__
from .archive_ops import (
    archive_create,
    archive_extract,
    archive_list,
    bulk_rename,
    compute_hashes,
    decrypt_file,
    delete_duplicate_files,
    diff_text_files,
    encrypt_file,
    find_duplicates,
    organize_folder,
)
from .data_ops import convert_data_file
from .doc_editor import TEXT_EDITABLE_EXTS
from .engine import SscDocEngine
from .image_ops import generate_favicon_pack, image_collage, image_info, image_process
from .media_ops import extract_or_convert_audio, media_probe, media_trim, video_convert_compress, video_to_gif
from .ocr_ops import run_ocr
from .pdf_ops import (
    images_to_pdf,
    pdf_compress,
    pdf_extract_text,
    pdf_info,
    pdf_merge,
    pdf_modify_pages,
    pdf_protect,
    pdf_split,
    pdf_strip_metadata,
    pdf_to_images,
    pdf_unlock,
    pdf_watermark_and_numbers,
)
from .recipes import RECIPES, run_recipe
from .security import audit_pdf_security, sanitize_pdf_document

console = Console()

app = typer.Typer(
    name="sscDocTool",
    help="sscDocTool — Güvenli PDF Editörü, Çoklu Belge Düzenleyici ve Hepsi Bir Arada Dosya Atölyesi (GUI + CLI).",
    no_args_is_help=False,
    rich_markup_mode="rich",
)

pdf_app = typer.Typer(help="Toplu PDF araçları (birleştir, böl, sıkıştır, görsele çevir, filigran, şifrele)")
image_app = typer.Typer(help="Görsel Stüdyosu (dönüştür, boyutlandır, sıkıştır, EXIF temizle, kolaj, favicon)")
media_app = typer.Typer(help="Ses & Video Stüdyosu (FFmpeg sıkıştırma, ses çıkarma, kırpma, GIF)")
data_app = typer.Typer(help="Belge & Veri Dönüştürücü (DOCX/MD/TXT/PDF/HTML/CSV/JSON/XLSX/YAML/TOML)")
archive_app = typer.Typer(help="Arşiv İşlemleri (ZIP/TAR.GZ/7Z oluştur, listele, çıkart)")
folder_app = typer.Typer(help="Klasör Araçları (toplu yeniden adlandırma, kopya avcısı, düzenleyici)")
security_app = typer.Typer(help="Güvenlik & Araçlar (Hash, AES-256-GCM şifreleme, dosya farkı)")
recipe_app = typer.Typer(help="Çok adımlı hazır iş akışları (reçeteler)")

app.add_typer(pdf_app, name="pdf")
app.add_typer(image_app, name="image")
app.add_typer(media_app, name="media")
app.add_typer(data_app, name="data")
app.add_typer(archive_app, name="archive")
app.add_typer(folder_app, name="folder")
app.add_typer(security_app, name="security")
app.add_typer(recipe_app, name="recipe")


def _emit(data: Any, as_json: bool = False, title: str = "Tamamlandı") -> None:
    if as_json:
        typer.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        return
    console.print(f"[bold green]✓ {title}[/bold green]")
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, (list, dict)) and len(str(v)) > 220:
                console.print(f"  [cyan]{k}[/cyan]: ({type(v).__name__}, {len(v)} öğe)")
            else:
                console.print(f"  [cyan]{k}[/cyan]: {v}")


def launch_sscdoctool_gui(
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
            title="sscDocTool — Belge, PDF ve Dosya Stüdyosu",
            port=port,
            open_browser=not no_open,
            use_app_window=not browser,
            width=1460,
            height=920,
            hide_console_on_double_click=hide_console,
            initial_path=f"/auth/{auth.bootstrap_token}",
            enable_heartbeat_shutdown=True,
        )
    finally:
        engine.cleanup()
        # Guarantee zero lingering daemon threads or background processes after GUI window closes
        if "pytest" not in sys.modules:
            try:
                if sys.stdout:
                    sys.stdout.flush()
                if sys.stderr:
                    sys.stderr.flush()
            except Exception:
                pass
            os._exit(0)


@app.callback(invoke_without_command=True)
def default_entry(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-v", help="Sürüm bilgisini göster"),
) -> None:
    if version:
        typer.echo(f"sscDocTool {__version__}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        launch_sscdoctool_gui()


# ===========================================================================
# GUI & Studio Direct Commands
# ===========================================================================
@app.command("ui")
def cmd_ui(
    file: Optional[Path] = typer.Argument(None, help="Açılışta yüklenecek PDF veya metin/DOCX belgesi (isteğe bağlı)"),
    port: int = typer.Option(0, "--port", "-p"),
    browser: bool = typer.Option(False, "--browser"),
    no_open: bool = typer.Option(False, "--no-open"),
) -> None:
    """sscDocTool masaüstü arayüzünü açar."""
    launch_sscdoctool_gui(initial_file=file, port=port, browser=browser, no_open=no_open, hide_console=False)


@app.command("open")
def cmd_open(file: Path = typer.Argument(..., help="sscDocTool arayüzünde açılacak PDF veya belge")) -> None:
    """Belirtilen PDF veya metin/DOCX/MD/CSV/JSON/XLSX dosyasını doğrudan sscDocTool'da açar."""
    launch_sscdoctool_gui(initial_file=file, hide_console=False)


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
            page_hits = 0
            for rect in page.search_for(pattern):
                page.add_redact_annot(rect, fill=(0, 0, 0))
                hits += 1
                page_hits += 1
            if page_hits:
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
    eng = SscDocEngine()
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
    eng = SscDocEngine()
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
    eng = SscDocEngine()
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
    eng = SscDocEngine()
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
    eng = SscDocEngine()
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


@app.command("ocr")
def cmd_ocr(
    file: Path,
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
    dpi: int = typer.Option(200, "--dpi"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Görsel veya taranmış PDF dosyasından çevrimdışı OCR ile metin çıkarır."""
    res = run_ocr(file, output=output, dpi=dpi)
    if json_out:
        _emit(res, True)
    elif output:
        _emit({"output": res["output"], "char_count": res["char_count"]}, False, "OCR Tamamlandı")
    else:
        typer.echo(res["text"])


@app.command("doc-convert")
def cmd_doc_convert(
    file: Path = typer.Argument(..., help="Dönüştürülecek belge (DOCX, MD, TXT, CSV, JSON, XLSX, YAML, HTML...)"),
    output: Path = typer.Option(..., "-o", "--output", help="Hedef dosya (örn. rapor.pdf, belge.docx, tablo.xlsx)"),
    fmt: Optional[str] = typer.Option(None, "-f", "--format"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Belgeleri DOCX, PDF, Markdown, HTML, TXT, CSV, JSON, XLSX, YAML arasında dönüştürür."""
    _emit(convert_data_file(file, output, target_format=fmt), json_out, "Belge Dönüştürüldü")


# ===========================================================================
# Integrated File Workbench Subcommand Groups
# ===========================================================================
@pdf_app.command("info")
def cmd_pdf_info(file: Path, json_out: bool = typer.Option(False, "--json")) -> None:
    """PDF sayfa sayısı, boyut ve metadata bilgisi."""
    _emit(pdf_info(file), json_out, "PDF Bilgisi")


@pdf_app.command("merge")
def cmd_pdf_merge(
    files: list[Path] = typer.Argument(..., help="Birleştirilecek PDF dosyaları"),
    output: Path = typer.Option(Path("birlesik.pdf"), "-o", "--output"),
    sort_name: bool = typer.Option(False, "--sort-name", help="Dosyaları doğal ad sırasına göre (1, 2, 10) sırala"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Birden çok PDF dosyasını tek PDF'te birleştirir."""
    _emit(pdf_merge(files, output, sort_by_name=sort_name), json_out, "PDF Birleştirildi")


@pdf_app.command("split")
def cmd_pdf_split(
    file: Path,
    output_dir: Path = typer.Option(Path("pdf_bolunmus"), "-o", "--output-dir"),
    ranges: Optional[str] = typer.Option(None, "-r", "--ranges", help="Ör: 1-3,5,8-end"),
    each: bool = typer.Option(False, "--each", help="Her sayfayı ayrı PDF yap"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF'ten sayfa çıkarır veya sayfalarına böler."""
    _emit(pdf_split(file, output_dir, ranges=ranges, each_page=each), json_out, "PDF Bölündü")


@pdf_app.command("compress")
def cmd_pdf_compress(
    file: Path,
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
    level: str = typer.Option("balanced", "-l", "--level", help="low | balanced | max"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF boyutunu küçültür."""
    out = output or file.with_name(f"{file.stem}_sikistirilmis.pdf")
    _emit(pdf_compress(file, out, level=level), json_out, "PDF Sıkıştırıldı")


@pdf_app.command("to-images")
def cmd_pdf_to_images(
    file: Path,
    output_dir: Path = typer.Option(Path("pdf_gorseller"), "-o", "--output-dir"),
    fmt: str = typer.Option("png", "-f", "--format", help="png | jpg | webp"),
    dpi: int = typer.Option(150, "--dpi"),
    pages: Optional[str] = typer.Option(None, "--pages"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF sayfalarını görsele dönüştürür."""
    _emit(pdf_to_images(file, output_dir, fmt=fmt, dpi=dpi, pages=pages), json_out, "PDF → Görsel")


@pdf_app.command("from-images")
def cmd_images_to_pdf(
    images: list[Path] = typer.Argument(...),
    output: Path = typer.Option(Path("gorseller.pdf"), "-o", "--output"),
    sort_name: bool = typer.Option(False, "--sort-name", help="Görselleri doğal ad sırasına göre sırala"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Görselleri tek PDF'te birleştirir."""
    _emit(images_to_pdf(images, output, sort_by_name=sort_name), json_out, "Görsel → PDF")


@pdf_app.command("text")
def cmd_pdf_text(
    file: Path,
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
    markdown: bool = typer.Option(False, "--markdown"),
    pages: Optional[str] = typer.Option(None, "--pages"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF içindeki metni çıkarır."""
    res = pdf_extract_text(file, pages=pages, as_markdown=markdown, output=output)
    if json_out:
        _emit(res, True)
    elif output:
        _emit({k: v for k, v in res.items() if k != "text"}, False, "Metin Kaydedildi")
    else:
        typer.echo(res["text"])


@pdf_app.command("modify")
def cmd_pdf_modify(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    rotate: int = typer.Option(0, "--rotate", help="90, 180 veya 270"),
    rotate_pages: Optional[str] = typer.Option(None, "--rotate-pages"),
    delete_pages: Optional[str] = typer.Option(None, "--delete-pages"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF sayfalarını döndürür veya siler."""
    _emit(pdf_modify_pages(file, output, rotate_angle=rotate, rotate_pages=rotate_pages, delete_pages=delete_pages), json_out, "PDF Güncellendi")


@pdf_app.command("watermark")
def cmd_pdf_watermark(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    text: Optional[str] = typer.Option(None, "-t", "--text"),
    numbers: bool = typer.Option(False, "--numbers", help="Sayfa numarası ekle"),
    opacity: float = typer.Option(0.22, "--opacity"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """PDF'e filigran ve/veya sayfa numarası ekler."""
    _emit(pdf_watermark_and_numbers(file, output, watermark_text=text, opacity=opacity, add_page_numbers=numbers), json_out, "Filigran Uygulandı")


@pdf_app.command("protect")
def cmd_pdf_protect(file: Path, output: Path = typer.Option(..., "-o", "--output"), password: str = typer.Option(..., "-p", "--password"), json_out: bool = typer.Option(False, "--json")) -> None:
    """PDF'i AES-256 parola ile korur."""
    _emit(pdf_protect(file, output, password), json_out, "PDF Şifrelendi")


@pdf_app.command("unlock")
def cmd_pdf_unlock(file: Path, output: Path = typer.Option(..., "-o", "--output"), password: str = typer.Option(..., "-p", "--password"), json_out: bool = typer.Option(False, "--json")) -> None:
    """Parolalı PDF'in şifresini kaldırır."""
    _emit(pdf_unlock(file, output, password), json_out, "PDF Kilidi Açıldı")


@pdf_app.command("strip-meta")
def cmd_pdf_strip(file: Path, output: Path = typer.Option(..., "-o", "--output"), json_out: bool = typer.Option(False, "--json")) -> None:
    """PDF metadata bilgilerini temizler."""
    _emit(pdf_strip_metadata(file, output), json_out, "Metadata Temizlendi")


# --- Image commands ---
@image_app.command("info")
def cmd_img_info(file: Path, json_out: bool = typer.Option(False, "--json")) -> None:
    """Görsel boyut, format ve EXIF bilgisi."""
    _emit(image_info(file), json_out, "Görsel Bilgisi")


@image_app.command("convert")
def cmd_img_convert(
    files: list[Path] = typer.Argument(...),
    to: str = typer.Option("webp", "--to", "-t", help="png|jpg|webp|ico|tiff|bmp|pdf"),
    output_dir: Optional[Path] = typer.Option(None, "-o", "--output-dir"),
    width: Optional[int] = typer.Option(None, "--width"),
    height: Optional[int] = typer.Option(None, "--height"),
    scale: Optional[float] = typer.Option(None, "--scale", help="Yüzde ölçek, ör. 50"),
    quality: int = typer.Option(85, "-q", "--quality"),
    target_kb: Optional[int] = typer.Option(None, "--target-kb"),
    rotate: int = typer.Option(0, "--rotate"),
    grayscale: bool = typer.Option(False, "--grayscale"),
    watermark: Optional[str] = typer.Option(None, "--watermark"),
    strip_exif: bool = typer.Option(False, "--strip-exif"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Görselleri toplu dönüştürür, boyutlandırır ve sıkıştırır."""
    ext = to.lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    results = []
    for f in files:
        out_dir = output_dir or f.parent
        out = out_dir / f"{f.stem}_out.{ext}" if out_dir == f.parent and f.suffix.lower().lstrip(".") == ext else out_dir / f"{f.stem}.{ext}"
        results.append(image_process(
            f, out, target_format=to, width=width, height=height, scale_percent=scale,
            quality=quality, target_kb=target_kb, rotate=rotate, grayscale=grayscale,
            watermark_text=watermark, strip_exif=strip_exif,
        ))
    _emit({"count": len(results), "results": results}, json_out, f"{len(results)} görsel işlendi")


@image_app.command("collage")
def cmd_img_collage(
    files: list[Path] = typer.Argument(...),
    output: Path = typer.Option(Path("kolaj.png"), "-o", "--output"),
    direction: str = typer.Option("vertical", "-d", "--direction", help="vertical | horizontal"),
    gap: int = typer.Option(8, "--gap"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Birden çok görseli dikey veya yatay birleştirir."""
    _emit(image_collage(files, output, direction=direction, gap=gap), json_out, "Kolaj Oluşturuldu")


@image_app.command("favicon")
def cmd_img_favicon(file: Path, output_dir: Path = typer.Option(Path("favicon_pack"), "-o", "--output-dir"), json_out: bool = typer.Option(False, "--json")) -> None:
    """Tek görselden çoklu boyutlu favicon paketi üretir."""
    _emit(generate_favicon_pack(file, output_dir), json_out, "Favicon Paketi Üretildi")


# --- Media commands ---
@media_app.command("probe")
def cmd_media_probe(file: Path, json_out: bool = typer.Option(False, "--json")) -> None:
    """Ses/video teknik bilgilerini gösterir."""
    _emit(media_probe(file), json_out, "Medya Bilgisi")


@media_app.command("video")
def cmd_media_video(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    crf: int = typer.Option(24, "--crf"),
    max_height: Optional[int] = typer.Option(None, "--max-height", help="Ör. 1080, 720, 480"),
    mute: bool = typer.Option(False, "--mute"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Videoyu dönüştürür ve sıkıştırır."""
    _emit(video_convert_compress(file, output, crf=crf, max_height=max_height, mute=mute), json_out, "Video İşlendi")


@media_app.command("audio")
def cmd_media_audio(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    bitrate: str = typer.Option("192k", "-b", "--bitrate"),
    normalize: bool = typer.Option(False, "--normalize"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Videodan ses çıkarır veya ses formatını dönüştürür."""
    _emit(extract_or_convert_audio(file, output, bitrate=bitrate, normalize=normalize), json_out, "Ses İşlendi")


@media_app.command("trim")
def cmd_media_trim(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    start: str = typer.Option("0", "--start", help="Başlangıç, ör. 00:00:10 veya 10"),
    end: Optional[str] = typer.Option(None, "--end"),
    duration: Optional[str] = typer.Option(None, "--duration"),
    reencode: bool = typer.Option(False, "--reencode"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Ses veya videoyu belirtilen aralığa göre kırpar."""
    _emit(media_trim(file, output, start=start, end=end, duration=duration, reencode=reencode), json_out, "Medya Kırpıldı")


@media_app.command("gif")
def cmd_media_gif(
    file: Path,
    output: Path = typer.Option(Path("animasyon.gif"), "-o", "--output"),
    fps: int = typer.Option(12, "--fps"),
    width: int = typer.Option(480, "--width"),
    start: Optional[str] = typer.Option(None, "--start"),
    duration: Optional[str] = typer.Option(None, "--duration"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Videodan optimize GIF oluşturur."""
    _emit(video_to_gif(file, output, fps=fps, width=width, start=start, duration=duration), json_out, "GIF Oluşturuldu")


# --- Data commands ---
@data_app.command("convert")
def cmd_data_convert(
    file: Path,
    output: Path = typer.Option(..., "-o", "--output"),
    fmt: Optional[str] = typer.Option(None, "-f", "--format"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """CSV, JSON, XLSX, YAML, TOML, Markdown, HTML, DOCX, PDF arası dönüşüm."""
    _emit(convert_data_file(file, output, target_format=fmt), json_out, "Dosya Dönüştürüldü")


# --- Archive commands ---
@archive_app.command("create")
def cmd_arc_create(files: list[Path] = typer.Argument(...), output: Path = typer.Option(Path("arsiv.zip"), "-o", "--output"), json_out: bool = typer.Option(False, "--json")) -> None:
    """ZIP, TAR.GZ veya 7Z arşivi oluşturur."""
    _emit(archive_create(files, output), json_out, "Arşiv Oluşturuldu")


@archive_app.command("list")
def cmd_arc_list(file: Path, json_out: bool = typer.Option(False, "--json")) -> None:
    """Arşiv içeriğini listeler."""
    res = archive_list(file)
    if json_out:
        _emit(res, True)
        return
    t = Table(title=f"Arşiv: {file.name} ({res['count']} öğe)")
    t.add_column("Dosya")
    t.add_column("Boyut", justify="right")
    for e in res["entries"][:100]:
        t.add_row(str(e["name"]), format_size(e.get("size", 0)))
    console.print(t)


@archive_app.command("extract")
def cmd_arc_extract(file: Path, output_dir: Path = typer.Option(Path("cikarilan"), "-o", "--output-dir"), password: Optional[str] = typer.Option(None, "-p", "--password"), json_out: bool = typer.Option(False, "--json")) -> None:
    """Arşivi güvenli biçimde dışarı çıkarır."""
    _emit(archive_extract(file, output_dir, password=password), json_out, "Arşiv Çıkarıldı")


# --- Folder commands ---
@folder_app.command("rename")
def cmd_folder_rename(
    folder: Path,
    prefix: str = typer.Option("", "--prefix"),
    suffix: str = typer.Option("", "--suffix"),
    find: str = typer.Option("", "--find"),
    replace: str = typer.Option("", "--replace"),
    regex: bool = typer.Option(False, "--regex"),
    lowercase: bool = typer.Option(False, "--lowercase"),
    numbering: bool = typer.Option(False, "--numbering"),
    date: bool = typer.Option(False, "--date"),
    ext: Optional[str] = typer.Option(None, "--ext", help="Ör: jpg,png"),
    apply: bool = typer.Option(False, "--apply", help="Olmadan sadece önizleme yapar"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Klasördeki dosyaları önizlemeli olarak toplu yeniden adlandırır."""
    res = bulk_rename(
        folder, prefix=prefix, suffix=suffix, find=find, replace=replace, use_regex=regex,
        lowercase=lowercase, add_numbering=numbering, add_date=date, extension_filter=ext, dry_run=not apply,
    )
    _emit(res, json_out, "Yeniden Adlandırma Uygulandı" if apply else "Yeniden Adlandırma Önizlemesi (--apply ile uygula)")


@folder_app.command("duplicates")
def cmd_folder_duplicates(
    folder: Path,
    recursive: bool = typer.Option(True, "--recursive/--no-recursive"),
    delete: bool = typer.Option(False, "--delete", help="Kopyaları sil (en eski kopyayı korur)"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """SHA-256 ile birebir kopya dosyaları bulur (isteğe bağlı temizler)."""
    res = find_duplicates(folder, recursive=recursive)
    if delete and res["duplicate_files"] > 0:
        to_del = [p for g in res["groups"] for p in g["duplicates"]]
        res["deletion"] = delete_duplicate_files(to_del)
    _emit(res, json_out, f"{res['duplicate_groups']} kopya grubu ({format_size(res['reclaimable_bytes'])} kazanılabilir)")


@folder_app.command("organize")
def cmd_folder_organize(
    folder: Path,
    mode: str = typer.Option("category", "-m", "--mode", help="category | date | extension"),
    apply: bool = typer.Option(False, "--apply"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Klasörü dosya türüne, tarihe veya uzantıya göre düzenler."""
    res = organize_folder(folder, mode=mode, dry_run=not apply)
    _emit(res, json_out, "Klasör Düzenlendi" if apply else "Düzenleme Önizlemesi (--apply ile uygula)")


# --- Security & utility commands ---
@security_app.command("hash")
def cmd_sec_hash(file: Path, verify: Optional[str] = typer.Option(None, "--verify"), json_out: bool = typer.Option(False, "--json")) -> None:
    """MD5, SHA-1, SHA-256 ve SHA-512 hash hesaplar/doğrular."""
    _emit(compute_hashes(file, expected=verify), json_out, "Hash Hesaplandı")


@security_app.command("encrypt")
def cmd_sec_encrypt(file: Path, output: Optional[Path] = typer.Option(None, "-o", "--output"), password: str = typer.Option(..., "-p", "--password"), json_out: bool = typer.Option(False, "--json")) -> None:
    """Dosyayı AES-256-GCM ile şifreler."""
    out = output or Path(f"{file}.sscenc")
    _emit(encrypt_file(file, out, password), json_out, "Dosya Şifrelendi")


@security_app.command("decrypt")
def cmd_sec_decrypt(file: Path, output: Path = typer.Option(..., "-o", "--output"), password: str = typer.Option(..., "-p", "--password"), json_out: bool = typer.Option(False, "--json")) -> None:
    """sscDocTool ile şifrelenmiş dosyayı çözer."""
    _emit(decrypt_file(file, output, password), json_out, "Şifre Çözüldü")


@security_app.command("diff")
def cmd_sec_diff(file_a: Path, file_b: Path, json_out: bool = typer.Option(False, "--json")) -> None:
    """İki metin/kod dosyasını karşılaştırır."""
    res = diff_text_files(file_a, file_b)
    if json_out:
        _emit(res, True)
    else:
        typer.echo(res["diff"] or "Dosyalar birebir aynı.")


# --- Recipe commands ---
@recipe_app.command("list")
def cmd_recipe_list() -> None:
    """Hazır çok adımlı reçeteleri listeler."""
    t = Table(title="sscDocTool Hazır Reçeteler")
    t.add_column("ID", style="cyan")
    t.add_column("Ad", style="bold")
    t.add_column("Açıklama")
    for rid, info in RECIPES.items():
        t.add_row(rid, info["name"], info["description"])
    console.print(t)


@recipe_app.command("run")
def cmd_recipe_run(
    recipe_id: str,
    files: list[Path] = typer.Argument(...),
    output_dir: Path = typer.Option(Path("recete_cikti"), "-o", "--output-dir"),
    watermark: Optional[str] = typer.Option(None, "--watermark"),
    max_width: int = typer.Option(1920, "--max-width"),
    quality: int = typer.Option(82, "--quality"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Hazır çok adımlı iş akışını çalıştırır."""
    _emit(run_recipe(recipe_id, files, output_dir, watermark=watermark, max_width=max_width, quality=quality), json_out, f"Reçete Tamamlandı: {recipe_id}")


def main() -> None:
    # Support Windows "Open With" / dragging a PDF or text/DOCX/MD/CSV/JSON/XLSX file onto sscDocTool.exe
    if len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        candidate = Path(sys.argv[1])
        ext = candidate.suffix.lower()
        if candidate.is_file() and (ext == ".pdf" or ext in TEXT_EDITABLE_EXTS):
            launch_sscdoctool_gui(initial_file=candidate)
            return
    app()
