"""Unified hardened FastAPI server for sscDocTool (PDF Editor + Document Editor + All-in-One File Workbench)."""

from __future__ import annotations

import base64
from contextlib import asynccontextmanager
import io
import os
import shutil
import sys
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel

from mytools_common.config import load_config, save_config
from mytools_common.launcher import pick_files_dialog, pick_folder_dialog
from mytools_common.paths import find_ffmpeg, get_app_data_dir
from mytools_common.text_utils import format_size, safe_filename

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
from .doc_editor import TEXT_EDITABLE_EXTS, TextDocumentManager
from .engine import SscDocEngine
from .fonts import get_font_registry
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
from .security import SESSION_COOKIE_NAME, SecurityHardeningMiddleware, SessionAuthManager


def _resolve_static_dir() -> Path:
    here = Path(__file__).resolve().parent / "static"
    if here.is_dir():
        return here
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(getattr(sys, "_MEIPASS")) / "sscdoctool" / "static"
        if candidate.is_dir():
            return candidate
    return here


def _save_dialog(
    title: str = "Farklı Kaydet — sscDocTool",
    initial_name: str = "belge.pdf",
    default_ext: str = ".pdf",
    filetypes: Optional[list[tuple[str, str]]] = None,
    initial_dir: Optional[str] = None,
) -> Optional[str]:
    result: list[Optional[str]] = [None]

    def _run() -> None:
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            selected = filedialog.asksaveasfilename(
                title=title,
                defaultextension=default_ext,
                initialfile=initial_name,
                initialdir=initial_dir or str(Path.home()),
                filetypes=filetypes or [("PDF Belgesi", "*.pdf"), ("Word Belgesi", "*.docx"), ("Markdown", "*.md"), ("Tüm Dosyalar", "*.*")],
            )
            root.destroy()
            result[0] = selected or None
        except Exception:
            result[0] = None

    t = threading.Thread(target=_run)
    t.start()
    t.join()
    return result[0]


# --- Pydantic Schemas ---
class BlankDocReq(BaseModel):
    title: str = "Yeni_Belge.pdf"
    pages: int = 1


class NewTextDocReq(BaseModel):
    title: str = "Yeni_Belge.md"
    kind: str = "md"
    content: str = ""


class UpdateTextDocReq(BaseModel):
    content: str


class SaveTextDocReq(BaseModel):
    save_as: bool = False


class UnlockReq(BaseModel):
    password: str


class AddTextReq(BaseModel):
    x_pct: float
    y_pct: float
    text: str
    font_size: float = 14.0
    color: str = "#111111"
    bold: bool = False
    italic: bool = False
    font_family: Optional[str] = None
    bg_whiteout: bool = False
    width_pct: float = 0.0
    height_pct: float = 0.0


class EditTextReq(BaseModel):
    x0_pct: float
    y0_pct: float
    x1_pct: float
    y1_pct: float
    new_text: str
    font_size: float = 12.0
    color: str = "#111111"
    bold: bool = False
    italic: bool = False
    serif: bool = False
    mono: bool = False
    font_family: Optional[str] = None
    pdf_font_name: str = ""
    original_bold: Optional[bool] = None
    original_italic: Optional[bool] = None
    origin_x_pct: Optional[float] = None
    origin_y_pct: Optional[float] = None


class FindReplaceReq(BaseModel):
    find_text: str
    replace_text: str
    page_num: Optional[int] = None
    case_sensitive: bool = False


class HighlightReq(BaseModel):
    x0_pct: float
    y0_pct: float
    x1_pct: float
    y1_pct: float
    color: str = "#fde047"
    opacity: float = 0.38


class ShapeReq(BaseModel):
    shape: str = "rect"
    x0_pct: float
    y0_pct: float
    x1_pct: float
    y1_pct: float
    color: str = "#ef4444"
    fill_color: Optional[str] = None
    stroke_width: float = 2.0
    opacity: float = 1.0


class InkReq(BaseModel):
    strokes: list[list[list[float]]]
    color: str = "#1d4ed8"
    stroke_width: float = 2.5


class StickyNoteReq(BaseModel):
    x_pct: float
    y_pct: float
    note_text: str
    title: str = "Not"


class RedactReq(BaseModel):
    x0_pct: float
    y0_pct: float
    x1_pct: float
    y1_pct: float
    fill_color: str = "#000000"
    replacement_text: str = ""


class PlaceSignatureReq(BaseModel):
    data_url: str
    x0_pct: float
    y0_pct: float
    x1_pct: float
    y1_pct: float


class SaveSignatureReq(BaseModel):
    name: str
    data_url: str


class ReorderReq(BaseModel):
    order: list[int]


class RotateReq(BaseModel):
    delta: int = 90


class ExtractReq(BaseModel):
    pages: list[int]


class WatermarkReq(BaseModel):
    watermark: str = ""
    opacity: float = 0.2
    page_numbers: bool = False
    header_text: str = ""
    footer_text: str = ""


class CompressReq(BaseModel):
    level: str = "balanced"


class SanitizeReq(BaseModel):
    strip_links: bool = False


class MetadataReq(BaseModel):
    title: str = ""
    author: str = ""
    subject: str = ""
    keywords: str = ""
    creator: str = ""


class SaveDiskReq(BaseModel):
    password: Optional[str] = None
    save_as: bool = False


class FillFormReq(BaseModel):
    values: dict[str, Any]
    flatten: bool = False


class FolderRenameReq(BaseModel):
    folder: str
    prefix: str = ""
    suffix: str = ""
    find: str = ""
    replace: str = ""
    use_regex: bool = False
    lowercase: bool = False
    add_numbering: bool = False
    start_num: int = 1
    add_date: bool = False
    extension_filter: Optional[str] = None
    dry_run: bool = True


class FolderScanReq(BaseModel):
    folder: str
    recursive: bool = True
    min_size_bytes: int = 1


class DeletePathsReq(BaseModel):
    paths: list[str]


class OrganizeReq(BaseModel):
    folder: str
    mode: str = "category"
    dry_run: bool = True


def create_app(initial_file: Optional[str | Path] = None) -> tuple[FastAPI, SessionAuthManager, SscDocEngine]:
    """Create the unified, security-hardened sscDocTool FastAPI application."""
    auth = SessionAuthManager()
    engine = SscDocEngine()
    text_mgr = TextDocumentManager()
    static_dir = _resolve_static_dir()

    outputs_root = get_app_data_dir("sscdoctool") / "outputs"
    outputs_root.mkdir(parents=True, exist_ok=True)
    output_registry: dict[str, Path] = {}

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        try:
            yield
        finally:
            engine.cleanup()

    app = FastAPI(
        title="sscDocTool",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )
    app.add_middleware(SecurityHardeningMiddleware, auth=auth)
    app.state.engine = engine
    app.state.text_mgr = text_mgr
    app.state.auth = auth

    initial_doc_id: Optional[str] = None
    initial_doc_category: Optional[str] = None
    if initial_file:
        p = Path(initial_file)
        if p.is_file():
            try:
                if p.suffix.lower() == ".pdf":
                    info = engine.open_path(p)
                    initial_doc_id = info["doc_id"]
                    initial_doc_category = "pdf"
                elif p.suffix.lower() in TEXT_EDITABLE_EXTS:
                    info = text_mgr.open_path(p)
                    initial_doc_id = info["doc_id"]
                    initial_doc_category = "text"
            except Exception:
                pass

    def _register_output(path: Path) -> dict[str, Any]:
        token = uuid.uuid4().hex[:14]
        output_registry[token] = path
        sz = path.stat().st_size if path.exists() else 0
        return {
            "token": token,
            "name": path.name,
            "path": str(path),
            "size_bytes": sz,
            "size_human": format_size(sz),
            "download_url": f"/api/tools/download/{token}",
        }

    def _register_many(paths: list[str | Path], zip_label: str = "sonuclar") -> dict[str, Any]:
        items = [_register_output(Path(p)) for p in paths]
        zip_info = None
        if len(paths) > 1:
            zpath = outputs_root / f"{safe_filename(zip_label)}_{uuid.uuid4().hex[:6]}.zip"
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in paths:
                    fp = Path(p)
                    if fp.is_file():
                        zf.write(fp, arcname=fp.name)
            zip_info = _register_output(zpath)
        return {"files": items, "zip": zip_info}

    async def _save_uploads(files: list[UploadFile], workdir: Path) -> list[Path]:
        saved: list[Path] = []
        for idx, up in enumerate(files):
            fname = safe_filename(up.filename or f"dosya_{idx}", default=f"dosya_{idx}")
            dest = workdir / f"{idx:04d}_{fname}"
            dest.write_bytes(await up.read())
            saved.append(dest)
        return saved

    # =======================================================================
    # Health, Auth Bootstrap & Static Assets
    # =======================================================================
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "app": "sscDocTool", "version": __version__}

    @app.get("/auth/{token}")
    def auth_bootstrap(token: str) -> Response:
        if not auth.consume_bootstrap(token):
            raise HTTPException(status_code=403, detail="Geçersiz veya süresi dolmuş güvenlik anahtarı.")
        resp = RedirectResponse(url="/", status_code=302)
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=auth.session_id,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return resp

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html", media_type="text/html; charset=utf-8")

    @app.get("/static/{filename}")
    def serve_static(filename: str) -> FileResponse:
        allowed = {
            "app.js": "application/javascript; charset=utf-8",
            "workbench.js": "application/javascript; charset=utf-8",
            "style.css": "text/css; charset=utf-8",
            "favicon.ico": "image/x-icon",
        }
        if filename not in allowed:
            raise HTTPException(status_code=404, detail="Dosya bulunamadı.")
        return FileResponse(static_dir / filename, media_type=allowed[filename])

    @app.get("/favicon.ico")
    def favicon() -> Response:
        ico = static_dir / "favicon.ico"
        if ico.is_file():
            return FileResponse(ico, media_type="image/x-icon")
        return Response(status_code=204)

    @app.get("/api/session/info")
    def session_info() -> dict[str, Any]:
        cfg = load_config()
        pdf_docs = [{**d, "doc_category": "pdf"} for d in engine.list_sessions()]
        text_docs = text_mgr.list_docs()
        return {
            "app": "sscDocTool",
            "version": __version__,
            "csrf_token": auth.csrf_token,
            "initial_doc_id": initial_doc_id,
            "initial_doc_category": initial_doc_category,
            "tour_done": bool(cfg.get("sscdoctool_tour_done", False)),
            "ffmpeg": bool(find_ffmpeg()),
            "recipes": RECIPES,
            "system_fonts": get_font_registry().list_families(),
            "docs": pdf_docs + text_docs,
            "signatures": engine.list_signatures(),
        }

    @app.get("/api/fonts")
    def list_system_fonts() -> dict[str, Any]:
        return {"fonts": get_font_registry().list_families()}

    @app.post("/api/session/tour-done")
    def mark_tour_done() -> dict[str, Any]:
        save_config({"sscdoctool_tour_done": True})
        return {"ok": True, "tour_done": True}

    # =======================================================================
    # Unified Open Dialog & Upload (Opens BOTH PDF and Text/DOCX/CSV/JSON/XLSX!)
    # =======================================================================
    @app.get("/api/docs")
    def list_docs() -> dict[str, Any]:
        pdf_docs = [{**d, "doc_category": "pdf"} for d in engine.list_sessions()]
        return {"docs": pdf_docs + text_mgr.list_docs()}

    @app.post("/api/docs/open-dialog")
    def open_dialog() -> dict[str, Any]:
        paths = pick_files_dialog(
            title="Belge Aç — sscDocTool",
            multiple=True,
            filetypes=[
                ("Tüm Desteklenen Belgeler", "*.pdf;*.docx;*.md;*.txt;*.csv;*.json;*.yaml;*.yml;*.xlsx;*.html;*.xml;*.py;*.js;*.ts;*.sql"),
                ("PDF Belgeleri", "*.pdf"),
                ("Word & Metin Belgeleri", "*.docx;*.md;*.txt;*.html"),
                ("Veri & Tablolar", "*.csv;*.tsv;*.xlsx;*.json;*.yaml;*.yml;*.toml"),
                ("Tüm Dosyalar", "*.*"),
            ],
        )
        opened = []
        for p in paths:
            ext = Path(p).suffix.lower()
            if ext == ".pdf":
                opened.append({**engine.open_path(p), "doc_category": "pdf"})
            else:
                opened.append(text_mgr.open_path(p))
        return {"ok": True, "opened": opened}

    @app.post("/api/docs/upload")
    async def upload_any_doc(file: UploadFile = File(...), password: str = Form(default="")) -> dict[str, Any]:
        try:
            raw = await file.read()
            if len(raw) > 250 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Dosya boyutu 250 MB sınırını aşıyor.")
            fname = file.filename or "belge.pdf"
            if Path(fname).suffix.lower() == ".pdf":
                info = {**engine.open_bytes(raw, filename=fname, password=password or None), "doc_category": "pdf"}
            else:
                info = text_mgr.open_bytes(raw, filename=fname)
            return {"ok": True, "doc": info}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/blank")
    def create_blank(req: BlankDocReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.create_blank(title=req.title, pages=req.pages), "doc_category": "pdf"}}

    @app.post("/api/docs/sample-tour")
    def create_sample_tour() -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.create_tour_sample(), "doc_category": "pdf"}}

    @app.post("/api/docs/from-images")
    async def create_from_images(files: list[UploadFile] = File(...), title: str = Form(default="Gorseller.pdf")) -> dict[str, Any]:
        try:
            blobs = [(f.filename or f"img_{i}.png", await f.read()) for i, f in enumerate(files)]
            return {"ok": True, "doc": {**engine.create_from_images(blobs, title=title), "doc_category": "pdf"}}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # =======================================================================
    # Text / DOCX / Markdown / CSV / JSON / XLSX Document Editor Endpoints
    # =======================================================================
    @app.post("/api/tdocs/new")
    def tdoc_new(req: NewTextDocReq) -> dict[str, Any]:
        return {"ok": True, "doc": text_mgr.create_new(title=req.title, kind=req.kind, content=req.content)}

    @app.get("/api/tdocs/{tdoc_id}")
    def tdoc_get(tdoc_id: str) -> dict[str, Any]:
        try:
            return {"doc": text_mgr.describe(text_mgr.get(tdoc_id), include_content=True)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.put("/api/tdocs/{tdoc_id}")
    def tdoc_update(tdoc_id: str, req: UpdateTextDocReq) -> dict[str, Any]:
        try:
            info = text_mgr.update_content(tdoc_id, req.content)
            info["preview_html"] = text_mgr.render_preview_html(tdoc_id)
            return {"ok": True, "doc": info}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/tdocs/{tdoc_id}/format")
    def tdoc_format(tdoc_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": text_mgr.format_content(tdoc_id)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Biçimlendirme hatası: {exc}") from exc

    @app.post("/api/tdocs/{tdoc_id}/save")
    def tdoc_save(tdoc_id: str, req: SaveTextDocReq) -> dict[str, Any]:
        sess = text_mgr.get(tdoc_id)
        target: Optional[str] = None
        if req.save_as or not sess.source_path:
            ext = Path(sess.name).suffix or ".md"
            init_dir = str(sess.source_path.parent) if sess.source_path else None
            target = _save_dialog(
                title="Belgeyi Farklı Kaydet — sscDocTool",
                initial_name=sess.name,
                default_ext=ext,
                initial_dir=init_dir,
            )
            if not target:
                return {"saved": False, "cancelled": True}
        return text_mgr.save_to_disk(tdoc_id, target_path=target)

    @app.post("/api/tdocs/{tdoc_id}/to-pdf")
    def tdoc_open_as_pdf(tdoc_id: str) -> dict[str, Any]:
        """Convert current text/DOCX/MD/CSV document into a PDF and open directly in PDF Editor tab!"""
        try:
            pdf_bytes, fname, _ = text_mgr.export_as_bytes(tdoc_id, "pdf")
            pdf_info_dict = {**engine.open_bytes(pdf_bytes, filename=fname), "doc_category": "pdf"}
            return {"ok": True, "doc": pdf_info_dict}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tdocs/{tdoc_id}/export/{fmt}")
    def tdoc_export(tdoc_id: str, fmt: str) -> Response:
        try:
            data, fname, mime = text_mgr.export_as_bytes(tdoc_id, fmt)
            return Response(
                content=data,
                media_type=mime,
                headers={"Content-Disposition": f'attachment; filename="{fname}"'},
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/tdocs/{tdoc_id}")
    def tdoc_close(tdoc_id: str) -> dict[str, Any]:
        return {"ok": text_mgr.close(tdoc_id)}

    # =======================================================================
    # Visual PDF Studio Endpoints
    # =======================================================================
    @app.get("/api/docs/{doc_id}")
    def get_doc(doc_id: str) -> dict[str, Any]:
        try:
            return {"doc": {**engine.describe_session(engine.get(doc_id)), "doc_category": "pdf"}}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/docs/{doc_id}")
    def close_doc(doc_id: str) -> dict[str, Any]:
        return {"ok": engine.close_session(doc_id)}

    @app.post("/api/docs/{doc_id}/unlock")
    def unlock_doc(doc_id: str, req: UnlockReq) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": {**engine.unlock_session(doc_id, req.password), "doc_category": "pdf"}}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/undo")
    def undo_doc(doc_id: str) -> dict[str, Any]:
        sess = engine.get(doc_id)
        with sess.lock:
            changed = sess.undo()
            return {"ok": changed, "doc": {**engine.describe_session(sess), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/redo")
    def redo_doc(doc_id: str) -> dict[str, Any]:
        sess = engine.get(doc_id)
        with sess.lock:
            changed = sess.redo()
            return {"ok": changed, "doc": {**engine.describe_session(sess), "doc_category": "pdf"}}

    @app.get("/api/docs/{doc_id}/pages/{page_num}/render")
    def render_page(
        doc_id: str,
        page_num: int,
        zoom: float = Query(default=1.4, ge=0.35, le=3.5),
        thumb: bool = Query(default=False),
    ) -> Response:
        try:
            png = engine.render_page_png(doc_id, page_num, zoom=zoom, thumb=thumb)
            return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/docs/{doc_id}/search")
    def search_doc(doc_id: str, q: str = "") -> dict[str, Any]:
        return engine.search_text(doc_id, q)

    @app.get("/api/docs/{doc_id}/text")
    def extract_text(doc_id: str, page: Optional[int] = None) -> dict[str, Any]:
        return engine.get_page_text(doc_id, page_num=page)

    @app.post("/api/docs/{doc_id}/pages/{page_num}/ocr")
    def ocr_page(doc_id: str, page_num: int) -> dict[str, Any]:
        try:
            return {"ok": True, **engine.ocr_page(doc_id, page_num)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/docs/{doc_id}/pages/{page_num}/text-lines")
    def get_text_lines(doc_id: str, page_num: int) -> dict[str, Any]:
        return {"page": page_num, "lines": engine.get_page_text_lines(doc_id, page_num)}

    @app.get("/api/docs/{doc_id}/fonts")
    def get_doc_fonts(doc_id: str) -> dict[str, Any]:
        return {"fonts": engine.get_doc_fonts(doc_id)}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/edit-text")
    def edit_text(doc_id: str, page_num: int, req: EditTextReq) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": {**engine.edit_text_region(doc_id, page_num, **req.model_dump()), "doc_category": "pdf"}}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/find-replace")
    def find_replace(doc_id: str, req: FindReplaceReq) -> dict[str, Any]:
        try:
            res = engine.find_and_replace_text(doc_id, **req.model_dump())
            res["doc"] = {**res["doc"], "doc_category": "pdf"}
            return {"ok": True, **res}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/pages/{page_num}/text")
    def add_text(doc_id: str, page_num: int, req: AddTextReq) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": {**engine.add_text(doc_id, page_num, **req.model_dump()), "doc_category": "pdf"}}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/pages/{page_num}/highlight")
    def add_highlight(doc_id: str, page_num: int, req: HighlightReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.add_highlight(doc_id, page_num, **req.model_dump()), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/shape")
    def add_shape(doc_id: str, page_num: int, req: ShapeReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.add_shape(doc_id, page_num, **req.model_dump()), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/ink")
    def add_ink(doc_id: str, page_num: int, req: InkReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.add_ink_drawing(doc_id, page_num, **req.model_dump()), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/note")
    def add_note(doc_id: str, page_num: int, req: StickyNoteReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.add_sticky_note(doc_id, page_num, **req.model_dump()), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/redact")
    def redact_area(doc_id: str, page_num: int, req: RedactReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.apply_true_redaction(doc_id, page_num, **req.model_dump()), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/signature")
    def place_signature(doc_id: str, page_num: int, req: PlaceSignatureReq) -> dict[str, Any]:
        try:
            if "," not in req.data_url:
                raise ValueError("Geçersiz görsel verisi.")
            raw = base64.b64decode(req.data_url.split(",", 1)[1])
            doc_info = engine.add_image_or_signature(
                doc_id, page_num, image_bytes=raw,
                x0_pct=req.x0_pct, y0_pct=req.y0_pct, x1_pct=req.x1_pct, y1_pct=req.y1_pct,
            )
            return {"ok": True, "doc": {**doc_info, "doc_category": "pdf"}}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/docs/{doc_id}/forms")
    def get_forms(doc_id: str) -> dict[str, Any]:
        return {"fields": engine.list_form_fields(doc_id)}

    @app.post("/api/docs/{doc_id}/forms")
    def fill_forms(doc_id: str, req: FillFormReq) -> dict[str, Any]:
        res = engine.fill_form_fields(doc_id, req.values, flatten=req.flatten)
        res["doc"] = {**res["doc"], "doc_category": "pdf"}
        return {"ok": True, **res}

    @app.post("/api/docs/{doc_id}/pages/reorder")
    def reorder_pages(doc_id: str, req: ReorderReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.reorder_pages(doc_id, req.order), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/rotate")
    def rotate_page(doc_id: str, page_num: int, req: RotateReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.rotate_page(doc_id, page_num, delta=req.delta), "doc_category": "pdf"}}

    @app.delete("/api/docs/{doc_id}/pages/{page_num}")
    def delete_page(doc_id: str, page_num: int) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": {**engine.delete_page(doc_id, page_num), "doc_category": "pdf"}}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/pages/{page_num}/duplicate")
    def dup_page(doc_id: str, page_num: int) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.duplicate_page(doc_id, page_num), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/insert-blank")
    def insert_blank(doc_id: str, page_num: int) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.insert_blank_page(doc_id, after_page=page_num), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/merge-upload")
    async def merge_upload(doc_id: str, file: UploadFile = File(...), insert_at: Optional[int] = Form(default=None)) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": {**engine.merge_pdf_bytes(doc_id, await file.read(), insert_at=insert_at), "doc_category": "pdf"}}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/extract")
    def extract_pages(doc_id: str, req: ExtractReq) -> Response:
        try:
            data = engine.extract_pages_bytes(doc_id, req.pages)
            return Response(content=data, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="secili_sayfalar.pdf"'})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/watermark")
    def apply_watermark(doc_id: str, req: WatermarkReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.add_watermark_and_numbers(doc_id, **req.model_dump()), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/compress")
    def compress_doc(doc_id: str, req: CompressReq) -> dict[str, Any]:
        res = engine.compress_in_place(doc_id, level=req.level)
        res["doc"] = {**res["doc"], "doc_category": "pdf"}
        return {"ok": True, **res}

    @app.get("/api/docs/{doc_id}/security/audit")
    def security_audit(doc_id: str) -> dict[str, Any]:
        return engine.audit_session(doc_id)

    @app.post("/api/docs/{doc_id}/security/sanitize")
    def security_sanitize(doc_id: str, req: SanitizeReq) -> dict[str, Any]:
        res = engine.sanitize_session(doc_id, strip_links=req.strip_links)
        res["doc"] = {**res["doc"], "doc_category": "pdf"}
        return {"ok": True, **res}

    @app.post("/api/docs/{doc_id}/metadata")
    def set_metadata(doc_id: str, req: MetadataReq) -> dict[str, Any]:
        return {"ok": True, "doc": {**engine.update_metadata(doc_id, req.model_dump()), "doc_category": "pdf"}}

    @app.post("/api/docs/{doc_id}/save")
    def save_doc(doc_id: str, req: SaveDiskReq) -> dict[str, Any]:
        sess = engine.get(doc_id)
        target: Optional[str] = None
        if req.save_as or not sess.source_path:
            init_dir = str(sess.source_path.parent) if sess.source_path else None
            target = _save_dialog(
                title="PDF Farklı Kaydet — sscDocTool",
                initial_name=sess.display_name,
                default_ext=".pdf",
                filetypes=[("PDF Belgesi", "*.pdf")],
                initial_dir=init_dir,
            )
            if not target:
                return {"saved": False, "cancelled": True}
        res = engine.save_to_disk(doc_id, target_path=target, password=req.password or None)
        res["doc"] = {**res["doc"], "doc_category": "pdf"}
        return res

    @app.post("/api/docs/{doc_id}/export-images")
    def export_images_zip(doc_id: str, dpi: int = Form(default=150)) -> Response:
        sess = engine.get(doc_id)
        zoom = max(0.7, min(3.0, dpi / 72.0))
        buf = io.BytesIO()
        stem = safe_filename(Path(sess.display_name).stem, default="sayfa")
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for pno in range(1, len(sess.doc) + 1):
                zf.writestr(f"{stem}_sayfa_{pno:03d}.png", engine.render_page_png(doc_id, pno, zoom=zoom))
        return Response(content=buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{stem}_gorseller.zip"'})

    @app.get("/api/signatures")
    def list_sigs() -> dict[str, Any]:
        return {"signatures": engine.list_signatures()}

    @app.post("/api/signatures")
    def save_sig(req: SaveSignatureReq) -> dict[str, Any]:
        try:
            return {"ok": True, "signature": engine.save_signature(req.name, req.data_url)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/signatures/{sig_id}")
    def del_sig(sig_id: str) -> dict[str, Any]:
        return {"ok": engine.delete_signature(sig_id)}

    # =======================================================================
    # Integrated File Workbench Tools (/api/tools/*) — All CSRF Protected!
    # =======================================================================
    @app.get("/api/tools/download/{token}")
    def tools_download(token: str) -> FileResponse:
        p = output_registry.get(token)
        if not p or not p.is_file():
            raise HTTPException(status_code=404, detail="Dosya bulunamadı.")
        return FileResponse(p, filename=p.name)

    @app.post("/api/tools/pick-folder")
    def tools_pick_folder() -> dict[str, Any]:
        return {"folder": pick_folder_dialog("Klasör Seçin — sscDocTool")}

    @app.post("/api/tools/open-outputs")
    def tools_open_outputs(path: str = Form(default="")) -> dict[str, Any]:
        # Only permit opening our outputs_root or files registered in output_registry
        target = outputs_root
        if path:
            candidate = Path(path).resolve()
            if str(candidate).startswith(str(outputs_root.resolve())):
                target = candidate.parent if candidate.is_file() else candidate
        if os.name == "nt" and target.exists():
            os.startfile(str(target))  # type: ignore[attr-defined]
        return {"opened": str(target)}

    @app.post("/api/tools/pdf")
    async def tools_pdf(
        action: str = Form(...),
        files: list[UploadFile] = File(...),
        ranges: str = Form(default=""),
        each_page: bool = Form(default=False),
        level: str = Form(default="balanced"),
        fmt: str = Form(default="png"),
        dpi: int = Form(default=150),
        rotate: int = Form(default=0),
        delete_pages: str = Form(default=""),
        watermark: str = Form(default=""),
        page_numbers: bool = Form(default=False),
        password: str = Form(default=""),
        as_markdown: bool = Form(default=False),
        sort_by_name: bool = Form(default=False),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"pdf_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_pdf_"))
        try:
            saved = await _save_uploads(files, in_dir)
            orig_names = [safe_filename(f.filename or f"dosya_{i}") for i, f in enumerate(files)]
            if sort_by_name and len(saved) > 1:
                from .pdf_ops import natural_sort_key

                paired = sorted(zip(orig_names, saved), key=lambda pair: natural_sort_key(pair[0]))
                orig_names = [p[0] for p in paired]
                saved = [p[1] for p in paired]
            job_dir.mkdir(parents=True, exist_ok=True)
            stem = safe_filename(Path(orig_names[0] if orig_names else "belge").stem)
            if action == "info":
                return {"ok": True, "info": pdf_info(saved[0])}
            if action == "merge":
                out = job_dir / f"{stem}_birlesik.pdf"
                res = pdf_merge(saved, out, sort_by_name=False)
                res["order"] = orig_names
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "split":
                res = pdf_split(saved[0], job_dir, ranges=ranges or None, each_page=each_page)
                return {"ok": True, "result": res, **_register_many(res["outputs"], f"{stem}_bolunmus")}
            if action == "compress":
                out = job_dir / f"{stem}_sikistirilmis.pdf"
                return {"ok": True, "result": pdf_compress(saved[0], out, level=level), **_register_many([out])}
            if action == "to_images":
                res = pdf_to_images(saved[0], job_dir, fmt=fmt, dpi=dpi, pages=ranges or None)
                return {"ok": True, "result": res, **_register_many(res["outputs"], f"{stem}_gorseller")}
            if action == "images_to_pdf":
                out = job_dir / f"{stem}_gorseller.pdf"
                res = images_to_pdf(saved, out, sort_by_name=False)
                res["order"] = orig_names
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "extract_text":
                ext = "md" if as_markdown else "txt"
                out = job_dir / f"{stem}.{ext}"
                res = pdf_extract_text(saved[0], pages=ranges or None, as_markdown=as_markdown, output=out)
                return {"ok": True, "result": res, "text": res["text"], **_register_many([out])}
            if action == "modify":
                out = job_dir / f"{stem}_duzenli.pdf"
                return {"ok": True, "result": pdf_modify_pages(saved[0], out, rotate_angle=rotate, rotate_pages=ranges or None, delete_pages=delete_pages or None), **_register_many([out])}
            if action == "watermark":
                out = job_dir / f"{stem}_filigranli.pdf"
                return {"ok": True, "result": pdf_watermark_and_numbers(saved[0], out, watermark_text=watermark or None, add_page_numbers=page_numbers), **_register_many([out])}
            if action == "protect":
                out = job_dir / f"{stem}_sifreli.pdf"
                return {"ok": True, "result": pdf_protect(saved[0], out, password=password), **_register_many([out])}
            if action == "unlock":
                out = job_dir / f"{stem}_acik.pdf"
                return {"ok": True, "result": pdf_unlock(saved[0], out, password=password), **_register_many([out])}
            if action == "strip_meta":
                out = job_dir / f"{stem}_temiz.pdf"
                return {"ok": True, "result": pdf_strip_metadata(saved[0], out), **_register_many([out])}
            raise HTTPException(status_code=400, detail=f"Bilinmeyen PDF işlemi: {action}")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/image")
    async def tools_image(
        action: str = Form(default="process"),
        files: list[UploadFile] = File(...),
        target_format: str = Form(default="webp"),
        width: Optional[int] = Form(default=None),
        height: Optional[int] = Form(default=None),
        scale_percent: Optional[float] = Form(default=None),
        quality: int = Form(default=85),
        target_kb: Optional[int] = Form(default=None),
        rotate: int = Form(default=0),
        flip_horizontal: bool = Form(default=False),
        flip_vertical: bool = Form(default=False),
        grayscale: bool = Form(default=False),
        watermark: str = Form(default=""),
        strip_exif: bool = Form(default=True),
        direction: str = Form(default="vertical"),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"img_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_img_"))
        try:
            saved = await _save_uploads(files, in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            if action == "info":
                return {"ok": True, "infos": [image_info(p) for p in saved]}
            if action == "collage":
                out = job_dir / f"kolaj.{target_format.lower().lstrip('.') or 'png'}"
                return {"ok": True, "result": image_collage(saved, out, direction=direction), **_register_many([out])}
            if action == "favicon":
                res = generate_favicon_pack(saved[0], job_dir)
                return {"ok": True, "result": res, **_register_many(res["outputs"], "favicon_paketi")}
            ext = target_format.lower().lstrip(".")
            if ext == "jpeg":
                ext = "jpg"
            outputs, details = [], []
            for up, sp in zip(files, saved):
                stem = safe_filename(Path(up.filename or "gorsel").stem)
                out = job_dir / f"{stem}.{ext}"
                res = image_process(
                    sp, out, target_format=target_format, width=width or None, height=height or None,
                    scale_percent=scale_percent or None, quality=quality, target_kb=target_kb or None,
                    rotate=rotate, flip_horizontal=flip_horizontal, flip_vertical=flip_vertical,
                    grayscale=grayscale, watermark_text=watermark or None, strip_exif=strip_exif,
                )
                outputs.append(res["output"])
                details.append(res)
            return {"ok": True, "results": details, **_register_many(outputs, "gorseller")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/ocr")
    async def tools_ocr(file: UploadFile = File(...), dpi: int = Form(default=200)) -> dict[str, Any]:
        job_dir = outputs_root / f"ocr_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_ocr_"))
        try:
            saved = await _save_uploads([file], in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            stem = safe_filename(Path(file.filename or "ocr").stem)
            out = job_dir / f"{stem}_ocr.txt"
            res = run_ocr(saved[0], output=out, dpi=dpi)
            return {"ok": True, "result": res, "text": res["text"], **_register_many([out])}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/media")
    async def tools_media(
        action: str = Form(...),
        file: UploadFile = File(...),
        target_format: str = Form(default="mp4"),
        crf: int = Form(default=24),
        max_height: Optional[int] = Form(default=None),
        mute: bool = Form(default=False),
        bitrate: str = Form(default="192k"),
        normalize: bool = Form(default=False),
        start: str = Form(default="0"),
        end: str = Form(default=""),
        duration: str = Form(default=""),
        fps: int = Form(default=12),
        gif_width: int = Form(default=480),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"med_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_med_"))
        try:
            saved = await _save_uploads([file], in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            stem = safe_filename(Path(file.filename or "medya").stem)
            ext = target_format.lower().lstrip(".")
            if action == "probe":
                return {"ok": True, "info": media_probe(saved[0])}
            if action == "video":
                out = job_dir / f"{stem}_islenmis.{ext or 'mp4'}"
                return {"ok": True, "result": video_convert_compress(saved[0], out, crf=crf, max_height=max_height or None, mute=mute), **_register_many([out])}
            if action == "audio":
                out = job_dir / f"{stem}.{ext or 'mp3'}"
                return {"ok": True, "result": extract_or_convert_audio(saved[0], out, bitrate=bitrate, normalize=normalize), **_register_many([out])}
            if action == "trim":
                src_ext = saved[0].suffix.lstrip(".") or "mp4"
                out = job_dir / f"{stem}_kirpilmis.{src_ext}"
                return {"ok": True, "result": media_trim(saved[0], out, start=start or "0", end=end or None, duration=duration or None), **_register_many([out])}
            if action == "gif":
                out = job_dir / f"{stem}.gif"
                return {"ok": True, "result": video_to_gif(saved[0], out, fps=fps, width=gif_width, start=start or None, duration=duration or None), **_register_many([out])}
            raise HTTPException(status_code=400, detail=f"Bilinmeyen medya işlemi: {action}")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/data")
    async def tools_data(file: UploadFile = File(...), target_format: str = Form(...)) -> dict[str, Any]:
        job_dir = outputs_root / f"data_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_data_"))
        try:
            saved = await _save_uploads([file], in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            stem = safe_filename(Path(file.filename or "veri").stem)
            ext = target_format.lower().lstrip(".")
            out = job_dir / f"{stem}.{ext}"
            if ext == "docx":
                # Allow converting MD/TXT/etc. directly to DOCX
                td = text_mgr.open_path(saved[0])
                raw_docx, _, _ = text_mgr.export_as_bytes(td["doc_id"], "docx")
                text_mgr.close(td["doc_id"])
                out.write_bytes(raw_docx)
                res = {"output": str(out), "format": "docx", "size_bytes": out.stat().st_size}
            elif ext == "pdf" and saved[0].suffix.lower() in TEXT_EDITABLE_EXTS:
                td = text_mgr.open_path(saved[0])
                raw_pdf, _, _ = text_mgr.export_as_bytes(td["doc_id"], "pdf")
                text_mgr.close(td["doc_id"])
                out.write_bytes(raw_pdf)
                res = {"output": str(out), "format": "pdf", "size_bytes": out.stat().st_size}
            else:
                res = convert_data_file(saved[0], out, target_format=ext)
            return {"ok": True, "result": res, **_register_many([out])}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/archive")
    async def tools_archive(
        action: str = Form(...),
        files: list[UploadFile] = File(...),
        fmt: str = Form(default="zip"),
        password: str = Form(default=""),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"arc_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_arc_"))
        try:
            saved = await _save_uploads(files, in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            if action == "create":
                ext = "tar.gz" if fmt == "tar.gz" else fmt.lower().lstrip(".")
                out = job_dir / f"arsiv.{ext}"
                return {"ok": True, "result": archive_create(saved, out, fmt=ext), **_register_many([out])}
            if action == "list":
                return {"ok": True, "result": archive_list(saved[0])}
            if action == "extract":
                res = archive_extract(saved[0], job_dir, password=password or None)
                extracted = [str(p) for p in job_dir.rglob("*") if p.is_file()]
                return {"ok": True, "result": res, **_register_many(extracted, "cikarilanlar")}
            raise HTTPException(status_code=400, detail=f"Bilinmeyen arşiv işlemi: {action}")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/folder/rename")
    def tools_folder_rename(req: FolderRenameReq) -> dict[str, Any]:
        try:
            return {"ok": True, "result": bulk_rename(**req.model_dump())}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tools/folder/duplicates")
    def tools_folder_dups(req: FolderScanReq) -> dict[str, Any]:
        try:
            return {"ok": True, "result": find_duplicates(req.folder, recursive=req.recursive, min_size_bytes=req.min_size_bytes)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tools/folder/duplicates/delete")
    def tools_folder_dups_del(req: DeletePathsReq) -> dict[str, Any]:
        return {"ok": True, "result": delete_duplicate_files(req.paths)}

    @app.post("/api/tools/folder/organize")
    def tools_folder_organize(req: OrganizeReq) -> dict[str, Any]:
        try:
            return {"ok": True, "result": organize_folder(req.folder, mode=req.mode, dry_run=req.dry_run)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tools/security/hash")
    async def tools_sec_hash(file: UploadFile = File(...), expected: str = Form(default="")) -> dict[str, Any]:
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_hash_"))
        try:
            saved = await _save_uploads([file], in_dir)
            return {"ok": True, "result": compute_hashes(saved[0], expected=expected or None)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/security/crypto")
    async def tools_sec_crypto(action: str = Form(...), file: UploadFile = File(...), password: str = Form(...)) -> dict[str, Any]:
        job_dir = outputs_root / f"sec_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_sec_"))
        try:
            saved = await _save_uploads([file], in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            orig_name = safe_filename(file.filename or "dosya")
            if action == "encrypt":
                out = job_dir / f"{orig_name}.sscenc"
                res = encrypt_file(saved[0], out, password)
            else:
                clean_name = orig_name[:-7] if orig_name.endswith(".sscenc") else (orig_name[:-6] if orig_name.endswith(".fcenc") else f"cozulmus_{orig_name}")
                out = job_dir / clean_name
                res = decrypt_file(saved[0], out, password)
            return {"ok": True, "result": res, **_register_many([out])}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/security/diff")
    async def tools_sec_diff(file_a: UploadFile = File(...), file_b: UploadFile = File(...)) -> dict[str, Any]:
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_diff_"))
        try:
            saved = await _save_uploads([file_a, file_b], in_dir)
            return {"ok": True, "result": diff_text_files(saved[0], saved[1])}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/tools/recipes")
    async def tools_recipes(
        recipe_id: str = Form(...),
        files: list[UploadFile] = File(...),
        watermark: str = Form(default=""),
        max_width: int = Form(default=1920),
        quality: int = Form(default=82),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"rcp_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="ssc_rcp_"))
        try:
            saved = await _save_uploads(files, in_dir)
            res = run_recipe(recipe_id, saved, job_dir, watermark=watermark or None, max_width=max_width, quality=quality)
            outs = res.get("outputs") or ([res["output"]] if res.get("output") else [])
            return {"ok": True, "result": res, **_register_many(outs, f"recete_{recipe_id}")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    return app, auth, engine
