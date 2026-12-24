"""Hardened FastAPI server for PDFStudio Desktop Reader & Editor."""

from __future__ import annotations

import base64
from contextlib import asynccontextmanager
import io
import os
import sys
import threading
import zipfile
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from mytools_common.config import load_config, save_config
from mytools_common.launcher import pick_files_dialog
from mytools_common.text_utils import safe_filename

from . import __version__
from .engine import PdfStudioEngine
from .security import (
    SESSION_COOKIE_NAME,
    SecurityHardeningMiddleware,
    SessionAuthManager,
)


def _resolve_static_dir() -> Path:
    here = Path(__file__).resolve().parent / "static"
    if here.is_dir():
        return here
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(getattr(sys, "_MEIPASS")) / "pdfstudio" / "static"
        if candidate.is_dir():
            return candidate
    return here


def _save_pdf_dialog(initial_name: str = "belge.pdf", initial_dir: Optional[str] = None) -> Optional[str]:
    result: list[Optional[str]] = [None]

    def _run() -> None:
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            selected = filedialog.asksaveasfilename(
                title="PDF Farklı Kaydet — PDFStudio",
                defaultextension=".pdf",
                initialfile=initial_name,
                initialdir=initial_dir or str(Path.home()),
                filetypes=[("PDF Belgesi", "*.pdf")],
            )
            root.destroy()
            result[0] = selected or None
        except Exception:
            result[0] = None

    t = threading.Thread(target=_run)
    t.start()
    t.join()
    return result[0]


# --- Pydantic request schemas ---
class BlankDocReq(BaseModel):
    title: str = "Yeni_Belge.pdf"
    pages: int = 1


class UnlockReq(BaseModel):
    password: str


class AddTextReq(BaseModel):
    x_pct: float
    y_pct: float
    text: str
    font_size: float = 14.0
    color: str = "#111111"
    bold: bool = False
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


def create_app(initial_file: Optional[str | Path] = None) -> tuple[FastAPI, SessionAuthManager, PdfStudioEngine]:
    """Create a security-hardened FastAPI application for PDFStudio."""
    auth = SessionAuthManager()
    engine = PdfStudioEngine()
    static_dir = _resolve_static_dir()

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        try:
            yield
        finally:
            engine.cleanup()

    app = FastAPI(
        title="PDFStudio",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )

    app.add_middleware(SecurityHardeningMiddleware, auth=auth)
    app.state.engine = engine
    app.state.auth = auth

    initial_doc_id: Optional[str] = None
    if initial_file:
        p = Path(initial_file)
        if p.is_file():
            try:
                info = engine.open_path(p)
                initial_doc_id = info["doc_id"]
            except Exception:
                pass

    # --- Health & One-Time Secure Auth Bootstrap ---
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "app": "PDFStudio", "version": __version__}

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
        """Provide per-session CSRF token to the authenticated desktop UI (requires HttpOnly cookie)."""
        cfg = load_config()
        return {
            "app": "PDFStudio",
            "version": __version__,
            "csrf_token": auth.csrf_token,
            "initial_doc_id": initial_doc_id,
            "tour_done": bool(cfg.get("pdfstudio_tour_done", False)),
            "docs": engine.list_sessions(),
            "signatures": engine.list_signatures(),
        }

    @app.post("/api/session/tour-done")
    def mark_tour_done() -> dict[str, Any]:
        save_config({"pdfstudio_tour_done": True})
        return {"ok": True, "tour_done": True}

    # --- Document Lifecycle ---
    @app.get("/api/docs")
    def list_docs() -> dict[str, Any]:
        return {"docs": engine.list_sessions()}

    @app.post("/api/docs/open-dialog")
    def open_dialog() -> dict[str, Any]:
        paths = pick_files_dialog(
            title="PDF Dosyası Aç — PDFStudio",
            multiple=True,
            filetypes=[("PDF Belgeleri", "*.pdf")],
        )
        opened = []
        for p in paths:
            opened.append(engine.open_path(p))
        return {"ok": True, "opened": opened}

    @app.post("/api/docs/upload")
    async def upload_pdf(file: UploadFile = File(...), password: str = Form(default="")) -> dict[str, Any]:
        try:
            raw = await file.read()
            if len(raw) > 250 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Dosya boyutu 250 MB sınırını aşıyor.")
            info = engine.open_bytes(raw, filename=file.filename or "belge.pdf", password=password or None)
            return {"ok": True, "doc": info}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/blank")
    def create_blank(req: BlankDocReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.create_blank(title=req.title, pages=req.pages)}

    @app.post("/api/docs/sample-tour")
    def create_sample_tour() -> dict[str, Any]:
        return {"ok": True, "doc": engine.create_tour_sample()}

    @app.post("/api/docs/from-images")
    async def create_from_images(files: list[UploadFile] = File(...), title: str = Form(default="Gorseller.pdf")) -> dict[str, Any]:
        try:
            blobs = [(f.filename or f"img_{i}.png", await f.read()) for i, f in enumerate(files)]
            return {"ok": True, "doc": engine.create_from_images(blobs, title=title)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/docs/{doc_id}")
    def get_doc(doc_id: str) -> dict[str, Any]:
        try:
            return {"doc": engine.describe_session(engine.get(doc_id))}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/docs/{doc_id}")
    def close_doc(doc_id: str) -> dict[str, Any]:
        return {"ok": engine.close_session(doc_id)}

    @app.post("/api/docs/{doc_id}/unlock")
    def unlock_doc(doc_id: str, req: UnlockReq) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": engine.unlock_session(doc_id, req.password)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/undo")
    def undo_doc(doc_id: str) -> dict[str, Any]:
        sess = engine.get(doc_id)
        with sess.lock:
            changed = sess.undo()
            return {"ok": changed, "doc": engine.describe_session(sess)}

    @app.post("/api/docs/{doc_id}/redo")
    def redo_doc(doc_id: str) -> dict[str, Any]:
        sess = engine.get(doc_id)
        with sess.lock:
            changed = sess.redo()
            return {"ok": changed, "doc": engine.describe_session(sess)}

    # --- Page Rendering, Search, Text & OCR ---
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
        try:
            return {"page": page_num, "lines": engine.get_page_text_lines(doc_id, page_num)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/pages/{page_num}/edit-text")
    def edit_text(doc_id: str, page_num: int, req: EditTextReq) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": engine.edit_text_region(doc_id, page_num, **req.model_dump())}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/find-replace")
    def find_replace(doc_id: str, req: FindReplaceReq) -> dict[str, Any]:
        try:
            return {"ok": True, **engine.find_and_replace_text(doc_id, **req.model_dump())}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # --- Interactive Editing Tools ---
    @app.post("/api/docs/{doc_id}/pages/{page_num}/text")
    def add_text(doc_id: str, page_num: int, req: AddTextReq) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": engine.add_text(doc_id, page_num, **req.model_dump())}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/pages/{page_num}/highlight")
    def add_highlight(doc_id: str, page_num: int, req: HighlightReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.add_highlight(doc_id, page_num, **req.model_dump())}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/shape")
    def add_shape(doc_id: str, page_num: int, req: ShapeReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.add_shape(doc_id, page_num, **req.model_dump())}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/ink")
    def add_ink(doc_id: str, page_num: int, req: InkReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.add_ink_drawing(doc_id, page_num, **req.model_dump())}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/note")
    def add_note(doc_id: str, page_num: int, req: StickyNoteReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.add_sticky_note(doc_id, page_num, **req.model_dump())}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/redact")
    def redact_area(doc_id: str, page_num: int, req: RedactReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.apply_true_redaction(doc_id, page_num, **req.model_dump())}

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
            return {"ok": True, "doc": doc_info}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # --- Forms ---
    @app.get("/api/docs/{doc_id}/forms")
    def get_forms(doc_id: str) -> dict[str, Any]:
        return {"fields": engine.list_form_fields(doc_id)}

    @app.post("/api/docs/{doc_id}/forms")
    def fill_forms(doc_id: str, req: FillFormReq) -> dict[str, Any]:
        return {"ok": True, **engine.fill_form_fields(doc_id, req.values, flatten=req.flatten)}

    # --- Page Organization ---
    @app.post("/api/docs/{doc_id}/pages/reorder")
    def reorder_pages(doc_id: str, req: ReorderReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.reorder_pages(doc_id, req.order)}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/rotate")
    def rotate_page(doc_id: str, page_num: int, req: RotateReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.rotate_page(doc_id, page_num, delta=req.delta)}

    @app.delete("/api/docs/{doc_id}/pages/{page_num}")
    def delete_page(doc_id: str, page_num: int) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": engine.delete_page(doc_id, page_num)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/pages/{page_num}/duplicate")
    def dup_page(doc_id: str, page_num: int) -> dict[str, Any]:
        return {"ok": True, "doc": engine.duplicate_page(doc_id, page_num)}

    @app.post("/api/docs/{doc_id}/pages/{page_num}/insert-blank")
    def insert_blank(doc_id: str, page_num: int) -> dict[str, Any]:
        return {"ok": True, "doc": engine.insert_blank_page(doc_id, after_page=page_num)}

    @app.post("/api/docs/{doc_id}/merge-upload")
    async def merge_upload(doc_id: str, file: UploadFile = File(...), insert_at: Optional[int] = Form(default=None)) -> dict[str, Any]:
        try:
            return {"ok": True, "doc": engine.merge_pdf_bytes(doc_id, await file.read(), insert_at=insert_at)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/docs/{doc_id}/extract")
    def extract_pages(doc_id: str, req: ExtractReq) -> Response:
        try:
            data = engine.extract_pages_bytes(doc_id, req.pages)
            return Response(
                content=data,
                media_type="application/pdf",
                headers={"Content-Disposition": 'attachment; filename="secili_sayfalar.pdf"'},
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # --- Watermark, Compress, Security Audit & Sanitize, Metadata ---
    @app.post("/api/docs/{doc_id}/watermark")
    def apply_watermark(doc_id: str, req: WatermarkReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.add_watermark_and_numbers(doc_id, **req.model_dump())}

    @app.post("/api/docs/{doc_id}/compress")
    def compress_doc(doc_id: str, req: CompressReq) -> dict[str, Any]:
        return {"ok": True, **engine.compress_in_place(doc_id, level=req.level)}

    @app.get("/api/docs/{doc_id}/security/audit")
    def security_audit(doc_id: str) -> dict[str, Any]:
        return engine.audit_session(doc_id)

    @app.post("/api/docs/{doc_id}/security/sanitize")
    def security_sanitize(doc_id: str, req: SanitizeReq) -> dict[str, Any]:
        return {"ok": True, **engine.sanitize_session(doc_id, strip_links=req.strip_links)}

    @app.post("/api/docs/{doc_id}/metadata")
    def set_metadata(doc_id: str, req: MetadataReq) -> dict[str, Any]:
        return {"ok": True, "doc": engine.update_metadata(doc_id, req.model_dump())}

    # --- Save / Save As / Export ---
    @app.post("/api/docs/{doc_id}/save")
    def save_doc(doc_id: str, req: SaveDiskReq) -> dict[str, Any]:
        sess = engine.get(doc_id)
        target: Optional[str] = None
        if req.save_as or not sess.source_path:
            init_dir = str(sess.source_path.parent) if sess.source_path else None
            target = _save_pdf_dialog(initial_name=sess.display_name, initial_dir=init_dir)
            if not target:
                return {"saved": False, "cancelled": True}
        return engine.save_to_disk(doc_id, target_path=target, password=req.password or None)

    @app.post("/api/docs/{doc_id}/download")
    def download_doc(doc_id: str, password: str = Form(default="")) -> Response:
        sess = engine.get(doc_id)
        data = engine.export_bytes(doc_id, password=password or None)
        fname = safe_filename(sess.display_name, default="belge.pdf")
        if not fname.lower().endswith(".pdf"):
            fname += ".pdf"
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    @app.post("/api/docs/{doc_id}/export-images")
    def export_images_zip(doc_id: str, dpi: int = Form(default=150)) -> Response:
        sess = engine.get(doc_id)
        zoom = max(0.7, min(3.0, dpi / 72.0))
        buf = io.BytesIO()
        stem = safe_filename(Path(sess.display_name).stem, default="sayfa")
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for pno in range(1, len(sess.doc) + 1):
                png = engine.render_page_png(doc_id, pno, zoom=zoom)
                zf.writestr(f"{stem}_sayfa_{pno:03d}.png", png)
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{stem}_gorseller.zip"'},
        )

    # --- Saved Local Signatures ---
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

    return app, auth, engine
