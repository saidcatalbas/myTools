"""Full-featured PDF Document Session Engine (Reader + Interactive Editor + Forms + Redaction + OCR)."""

from __future__ import annotations

import base64
import io
import os
import shutil
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz
from PIL import Image

from mytools_common.paths import get_app_data_dir
from mytools_common.text_utils import safe_filename

from .security import audit_pdf_security, sanitize_pdf_document

# Hard memory safety cap against maliciously oversized PDF pages (render bombs)
MAX_RENDER_DIM_PX = 4200
MAX_UNDO_STATES = 25


def _hex_to_rgb01(color_hex: str) -> tuple[float, float, float]:
    c = (color_hex or "#111111").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0.07, 0.07, 0.07)
    return (int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0)


def _find_unicode_font(bold: bool = False, mono: bool = False) -> Optional[str]:
    """Locate a Windows TrueType font with full Turkish Unicode glyph support."""
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if mono:
        candidates = ["consolab.ttf" if bold else "consola.ttf", "lucon.ttf"]
    elif bold:
        candidates = ["segoeuib.ttf", "arialbd.ttf", "calibrib.ttf", "tahomabd.ttf"]
    else:
        candidates = ["segoeui.ttf", "arial.ttf", "calibri.ttf", "tahoma.ttf"]
    for name in candidates:
        p = win_fonts / name
        if p.is_file():
            return str(p)
    return None


@dataclass
class PdfSession:
    doc_id: str
    doc: fitz.Document
    display_name: str
    source_path: Optional[Path] = None
    dirty: bool = False
    password_used: Optional[str] = None
    undo_stack: list[bytes] = field(default_factory=list)
    redo_stack: list[bytes] = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)

    def snapshot_for_undo(self) -> None:
        """Capture current PDF bytes before mutating so Ctrl+Z / Ctrl+Y works reliably."""
        data = self.doc.tobytes(garbage=1, deflate=True)
        self.undo_stack.append(data)
        if len(self.undo_stack) > MAX_UNDO_STATES:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self.dirty = True

    def undo(self) -> bool:
        if not self.undo_stack:
            return False
        current = self.doc.tobytes(garbage=1, deflate=True)
        prev = self.undo_stack.pop()
        self.redo_stack.append(current)
        new_doc = fitz.open(stream=prev, filetype="pdf")
        old_doc = self.doc
        self.doc = new_doc
        old_doc.close()
        self.dirty = True
        return True

    def redo(self) -> bool:
        if not self.redo_stack:
            return False
        current = self.doc.tobytes(garbage=1, deflate=True)
        nxt = self.redo_stack.pop()
        self.undo_stack.append(current)
        new_doc = fitz.open(stream=nxt, filetype="pdf")
        old_doc = self.doc
        self.doc = new_doc
        old_doc.close()
        self.dirty = True
        return True


class PdfStudioEngine:
    """Thread-safe manager for open PDF documents and all interactive editing operations."""

    def __init__(self) -> None:
        self._sessions: dict[str, PdfSession] = {}
        self._global_lock = threading.RLock()
        self.data_dir = get_app_data_dir("pdfstudio")
        self.sig_dir = self.data_dir / "signatures"
        self.sig_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="pdfstudio_sess_", dir=str(self.data_dir)))

    def cleanup(self) -> None:
        with self._global_lock:
            for sess in list(self._sessions.values()):
                try:
                    sess.doc.close()
                except Exception:
                    pass
            self._sessions.clear()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def get(self, doc_id: str) -> PdfSession:
        with self._global_lock:
            sess = self._sessions.get(doc_id)
            if not sess:
                raise KeyError(f"Açık belge bulunamadı: {doc_id}")
            return sess

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._global_lock:
            return [self.describe_session(s) for s in self._sessions.values()]

    def close_session(self, doc_id: str) -> bool:
        with self._global_lock:
            sess = self._sessions.pop(doc_id, None)
            if not sess:
                return False
            try:
                sess.doc.close()
            except Exception:
                pass
            return True

    def open_path(self, path: str | Path, password: Optional[str] = None) -> dict[str, Any]:
        p = Path(path).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"PDF bulunamadı: {p}")
        # Read into memory so the original file on Windows is NOT locked while editing!
        raw_bytes = p.read_bytes()
        doc = fitz.open(stream=raw_bytes, filetype="pdf")
        if doc.needs_pass and password:
            if not doc.authenticate(password):
                doc.close()
                raise ValueError("PDF parolası hatalı.")
        doc_id = uuid.uuid4().hex[:12]
        sess = PdfSession(doc_id=doc_id, doc=doc, display_name=p.name, source_path=p, password_used=password)
        with self._global_lock:
            self._sessions[doc_id] = sess
        return self.describe_session(sess)

    def open_bytes(self, data: bytes, filename: str = "belge.pdf", password: Optional[str] = None) -> dict[str, Any]:
        doc = fitz.open(stream=data, filetype="pdf")
        if doc.needs_pass and password:
            if not doc.authenticate(password):
                doc.close()
                raise ValueError("PDF parolası hatalı.")
        doc_id = uuid.uuid4().hex[:12]
        sess = PdfSession(doc_id=doc_id, doc=doc, display_name=safe_filename(filename, default="belge.pdf"), password_used=password)
        with self._global_lock:
            self._sessions[doc_id] = sess
        return self.describe_session(sess)

    def create_blank(self, title: str = "Yeni_Belge.pdf", pages: int = 1) -> dict[str, Any]:
        doc = fitz.open()
        for _ in range(max(1, min(50, pages))):
            doc.new_page(width=595, height=842)  # A4
        doc_id = uuid.uuid4().hex[:12]
        fname = safe_filename(title, default="Yeni_Belge")
        if not fname.lower().endswith(".pdf"):
            fname += ".pdf"
        sess = PdfSession(doc_id=doc_id, doc=doc, display_name=fname, dirty=True)
        with self._global_lock:
            self._sessions[doc_id] = sess
        return self.describe_session(sess)

    def create_from_images(self, image_blobs: list[tuple[str, bytes]], title: str = "Gorseller.pdf") -> dict[str, Any]:
        if not image_blobs:
            raise ValueError("En az bir görsel gereklidir.")
        pil_imgs: list[Image.Image] = []
        try:
            for _, raw in image_blobs:
                im = Image.open(io.BytesIO(raw))
                if im.mode != "RGB":
                    im = im.convert("RGB")
                pil_imgs.append(im)
            buf = io.BytesIO()
            pil_imgs[0].save(buf, format="PDF", resolution=150.0, save_all=True, append_images=pil_imgs[1:])
            return self.open_bytes(buf.getvalue(), filename=title)
        finally:
            for im in pil_imgs:
                im.close()

    def unlock_session(self, doc_id: str, password: str) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            if sess.doc.is_encrypted:
                if not sess.doc.authenticate(password):
                    raise ValueError("Parola hatalı.")
                sess.password_used = password
            return self.describe_session(sess)

    def describe_session(self, sess: PdfSession) -> dict[str, Any]:
        with sess.lock:
            locked = bool(sess.doc.is_encrypted)
            page_dims: list[dict[str, Any]] = []
            toc: list[dict[str, Any]] = []
            forms_count = 0
            if not locked:
                for idx, page in enumerate(sess.doc):
                    r = page.rect
                    page_dims.append({
                        "page": idx + 1,
                        "width": round(r.width, 2),
                        "height": round(r.height, 2),
                        "rotation": page.rotation,
                    })
                    try:
                        forms_count += sum(1 for _ in (page.widgets() or []))
                    except Exception:
                        pass
                try:
                    for lvl, title, pno in sess.doc.get_toc(simple=True):
                        toc.append({"level": lvl, "title": title, "page": pno})
                except Exception:
                    pass
            return {
                "doc_id": sess.doc_id,
                "name": sess.display_name,
                "source_path": str(sess.source_path) if sess.source_path else None,
                "locked": locked,
                "encrypted": bool(sess.doc.is_encrypted),
                "page_count": 0 if locked else len(sess.doc),
                "pages": page_dims,
                "toc": toc,
                "has_forms": forms_count > 0,
                "forms_count": forms_count,
                "dirty": sess.dirty,
                "can_undo": len(sess.undo_stack) > 0,
                "can_redo": len(sess.redo_stack) > 0,
                "metadata": {} if locked else dict(sess.doc.metadata or {}),
            }

    # -----------------------------------------------------------------------
    # Safe Raster Rendering (Immune to PDF JS exploits & render bombs)
    # -----------------------------------------------------------------------
    def render_page_png(self, doc_id: str, page_num: int, zoom: float = 1.5, thumb: bool = False) -> bytes:
        sess = self.get(doc_id)
        with sess.lock:
            if sess.doc.is_encrypted:
                raise ValueError("Belge şifreli, önce kilidi açın.")
            idx = page_num - 1
            if idx < 0 or idx >= len(sess.doc):
                raise IndexError("Geçersiz sayfa numarası.")
            page = sess.doc[idx]
            rect = page.rect
            scale = 0.28 if thumb else max(0.35, min(3.5, zoom))
            max_side = max(rect.width, rect.height, 1.0)
            if max_side * scale > MAX_RENDER_DIM_PX:
                scale = MAX_RENDER_DIM_PX / max_side
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            return pix.tobytes("png")

    # -----------------------------------------------------------------------
    # Search & Text Extraction & Offline OCR
    # -----------------------------------------------------------------------
    def search_text(self, doc_id: str, query: str) -> dict[str, Any]:
        sess = self.get(doc_id)
        q = (query or "").strip()
        if not q:
            return {"query": q, "total_matches": 0, "matches": []}
        with sess.lock:
            if sess.doc.is_encrypted:
                raise ValueError("Belge şifreli.")
            matches: list[dict[str, Any]] = []
            for idx, page in enumerate(sess.doc):
                r_page = page.rect
                rects = page.search_for(q)
                for rect in rects:
                    matches.append({
                        "page": idx + 1,
                        "x0_pct": round(rect.x0 / max(1.0, r_page.width), 5),
                        "y0_pct": round(rect.y0 / max(1.0, r_page.height), 5),
                        "x1_pct": round(rect.x1 / max(1.0, r_page.width), 5),
                        "y1_pct": round(rect.y1 / max(1.0, r_page.height), 5),
                    })
            return {"query": q, "total_matches": len(matches), "matches": matches[:500]}

    def get_page_text(self, doc_id: str, page_num: Optional[int] = None) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            if sess.doc.is_encrypted:
                raise ValueError("Belge şifreli.")
            if page_num:
                idx = page_num - 1
                txt = sess.doc[idx].get_text("text")
                return {"page": page_num, "text": txt}
            parts = [f"## Sayfa {i + 1}\n\n{p.get_text('text').strip()}" for i, p in enumerate(sess.doc)]
            return {"page": None, "text": "\n\n".join(parts)}

    def ocr_page(self, doc_id: str, page_num: int, dpi: int = 200) -> dict[str, Any]:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR

        sess = self.get(doc_id)
        with sess.lock:
            if sess.doc.is_encrypted:
                raise ValueError("Belge şifreli.")
            page = sess.doc[page_num - 1]
            mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)

        engine = RapidOCR()
        result, _ = engine(arr)
        lines = [str(item[1]) for item in (result or [])]
        return {"page": page_num, "text": "\n".join(lines), "line_count": len(lines)}

    # -----------------------------------------------------------------------
    # Interactive Page Editing (Coordinates normalized 0.0..1.0 to page rect!)
    # -----------------------------------------------------------------------
    def add_text(
        self,
        doc_id: str,
        page_num: int,
        *,
        x_pct: float,
        y_pct: float,
        text: str,
        font_size: float = 14.0,
        color: str = "#111111",
        bold: bool = False,
        bg_whiteout: bool = False,
        width_pct: float = 0.0,
        height_pct: float = 0.0,
    ) -> dict[str, Any]:
        if not text.strip():
            raise ValueError("Metin boş olamaz.")
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            x = x_pct * pr.width
            y = y_pct * pr.height
            rgb = _hex_to_rgb01(color)

            # Optional whiteout box underneath (for "cover & replace existing text")
            if bg_whiteout and width_pct > 0 and height_pct > 0:
                box = fitz.Rect(x, y, x + width_pct * pr.width, y + height_pct * pr.height)
                page.draw_rect(box, color=(1, 1, 1), fill=(1, 1, 1))

            fontfile = _find_unicode_font(bold=bold)
            fname = "tr_bold" if bold else "tr_reg"
            if fontfile:
                page.insert_font(fontname=fname, fontfile=fontfile)
            else:
                fname = "helv"

            lines = text.splitlines()
            line_h = font_size * 1.28
            for i, line in enumerate(lines):
                baseline_y = y + font_size + (i * line_h)
                page.insert_text(
                    fitz.Point(x, baseline_y),
                    line,
                    fontsize=font_size,
                    fontname=fname,
                    color=rgb,
                )
            return self.describe_session(sess)

    def add_highlight(
        self,
        doc_id: str,
        page_num: int,
        *,
        x0_pct: float,
        y0_pct: float,
        x1_pct: float,
        y1_pct: float,
        color: str = "#fde047",
        opacity: float = 0.38,
    ) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            rect = fitz.Rect(
                min(x0_pct, x1_pct) * pr.width,
                min(y0_pct, y1_pct) * pr.height,
                max(x0_pct, x1_pct) * pr.width,
                max(y0_pct, y1_pct) * pr.height,
            )
            rgb = _hex_to_rgb01(color)
            annot = page.add_highlight_annot(rect)
            annot.set_colors(stroke=rgb)
            annot.set_opacity(max(0.1, min(0.9, opacity)))
            annot.update()
            return self.describe_session(sess)

    def add_shape(
        self,
        doc_id: str,
        page_num: int,
        *,
        shape: str,  # rect | ellipse | line | arrow
        x0_pct: float,
        y0_pct: float,
        x1_pct: float,
        y1_pct: float,
        color: str = "#ef4444",
        fill_color: Optional[str] = None,
        stroke_width: float = 2.0,
        opacity: float = 1.0,
    ) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            p0 = fitz.Point(x0_pct * pr.width, y0_pct * pr.height)
            p1 = fitz.Point(x1_pct * pr.width, y1_pct * pr.height)
            rect = fitz.Rect(min(p0.x, p1.x), min(p0.y, p1.y), max(p0.x, p1.x), max(p0.y, p1.y))
            rgb = _hex_to_rgb01(color)
            fill_rgb = _hex_to_rgb01(fill_color) if fill_color else None

            sh = page.new_shape()
            if shape == "rect":
                sh.draw_rect(rect)
            elif shape == "ellipse":
                sh.draw_oval(rect)
            elif shape in ("line", "arrow"):
                sh.draw_line(p0, p1)
                if shape == "arrow":
                    import math

                    ang = math.atan2(p1.y - p0.y, p1.x - p0.x)
                    head = max(8.0, stroke_width * 4.5)
                    a1 = fitz.Point(p1.x - head * math.cos(ang - 0.45), p1.y - head * math.sin(ang - 0.45))
                    a2 = fitz.Point(p1.x - head * math.cos(ang + 0.45), p1.y - head * math.sin(ang + 0.45))
                    sh.draw_line(p1, a1)
                    sh.draw_line(p1, a2)
            sh.finish(color=rgb, fill=fill_rgb, width=stroke_width, stroke_opacity=opacity, fill_opacity=opacity * 0.35 if fill_rgb else 1.0)
            sh.commit()
            return self.describe_session(sess)

    def add_ink_drawing(
        self,
        doc_id: str,
        page_num: int,
        *,
        strokes: list[list[list[float]]],  # list of strokes, each stroke is list of [x_pct, y_pct]
        color: str = "#1d4ed8",
        stroke_width: float = 2.5,
    ) -> dict[str, Any]:
        if not strokes:
            raise ValueError("Çizim verisi boş.")
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            rgb = _hex_to_rgb01(color)
            sh = page.new_shape()
            for stroke in strokes:
                if len(stroke) < 2:
                    continue
                pts = [fitz.Point(pt[0] * pr.width, pt[1] * pr.height) for pt in stroke]
                sh.draw_polyline(pts)
            sh.finish(color=rgb, width=stroke_width, lineCap=1, lineJoin=1)
            sh.commit()
            return self.describe_session(sess)

    def add_sticky_note(
        self,
        doc_id: str,
        page_num: int,
        *,
        x_pct: float,
        y_pct: float,
        note_text: str,
        title: str = "Not",
    ) -> dict[str, Any]:
        if not note_text.strip():
            raise ValueError("Not içeriği boş olamaz.")
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            annot = page.add_text_annot(fitz.Point(x_pct * pr.width, y_pct * pr.height), note_text, icon="Note")
            annot.set_info(title=title)
            annot.update()
            return self.describe_session(sess)

    def apply_true_redaction(
        self,
        doc_id: str,
        page_num: int,
        *,
        x0_pct: float,
        y0_pct: float,
        x1_pct: float,
        y1_pct: float,
        fill_color: str = "#000000",
        replacement_text: str = "",
    ) -> dict[str, Any]:
        """Permanently destroy underlying text/graphics inside rect using real PDF redaction!"""
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            rect = fitz.Rect(
                min(x0_pct, x1_pct) * pr.width,
                min(y0_pct, y1_pct) * pr.height,
                max(x0_pct, x1_pct) * pr.width,
                max(y0_pct, y1_pct) * pr.height,
            )
            rgb = _hex_to_rgb01(fill_color)
            page.add_redact_annot(rect, fill=rgb)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)

            if replacement_text.strip():
                fontfile = _find_unicode_font(bold=False)
                fname = "tr_reg"
                if fontfile:
                    page.insert_font(fontname=fname, fontfile=fontfile)
                else:
                    fname = "helv"
                text_rgb = (1, 1, 1) if sum(rgb) < 1.2 else (0.07, 0.07, 0.07)
                fs = max(8.0, min(16.0, rect.height * 0.65))
                page.insert_text(fitz.Point(rect.x0 + 3, rect.y0 + fs + 1), replacement_text, fontsize=fs, fontname=fname, color=text_rgb)
            return self.describe_session(sess)

    def add_image_or_signature(
        self,
        doc_id: str,
        page_num: int,
        *,
        image_bytes: bytes,
        x0_pct: float,
        y0_pct: float,
        x1_pct: float,
        y1_pct: float,
    ) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            rect = fitz.Rect(
                min(x0_pct, x1_pct) * pr.width,
                min(y0_pct, y1_pct) * pr.height,
                max(x0_pct, x1_pct) * pr.width,
                max(y0_pct, y1_pct) * pr.height,
            )
            if rect.width < 10 or rect.height < 10:
                rect = fitz.Rect(rect.x0, rect.y0, rect.x0 + 160, rect.y0 + 64)
            page.insert_image(rect, stream=image_bytes, keep_proportion=True)
            return self.describe_session(sess)

    # -----------------------------------------------------------------------
    # Interactive AcroForm Reading, Filling & Flattening
    # -----------------------------------------------------------------------
    def list_form_fields(self, doc_id: str) -> list[dict[str, Any]]:
        sess = self.get(doc_id)
        with sess.lock:
            fields: list[dict[str, Any]] = []
            for idx, page in enumerate(sess.doc):
                for w in page.widgets() or []:
                    fields.append({
                        "page": idx + 1,
                        "name": w.field_name,
                        "label": w.field_label or w.field_name,
                        "type": w.field_type_string,
                        "value": w.field_value,
                        "choices": list(w.choice_values or []) if hasattr(w, "choice_values") and w.choice_values else [],
                    })
            return fields

    def fill_form_fields(self, doc_id: str, values: dict[str, Any], flatten: bool = False) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            updated = 0
            for page in sess.doc:
                for w in page.widgets() or []:
                    if w.field_name in values:
                        val = values[w.field_name]
                        if w.field_type == fitz.PDF_WIDGET_TYPE_CHECKBOX:
                            w.field_value = bool(val)
                        else:
                            w.field_value = str(val)
                        w.update()
                        updated += 1
            if flatten:
                # Burn form appearance into static page content so values cannot be silently altered
                baked = sess.doc.convert_to_pdf() if not sess.doc.is_pdf else None
                if baked is None:
                    # Bake via bake() in PyMuPDF 1.24+
                    try:
                        sess.doc.bake(annots=False, widgets=True)
                    except Exception:
                        pass
            return {"updated_fields": updated, "doc": self.describe_session(sess)}

    # -----------------------------------------------------------------------
    # Page Organization (Reorder, Rotate, Delete, Duplicate, Insert, Merge, Extract)
    # -----------------------------------------------------------------------
    def reorder_pages(self, doc_id: str, new_order_1based: list[int]) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            n = len(sess.doc)
            indices = [p - 1 for p in new_order_1based if 1 <= p <= n]
            if not indices:
                raise ValueError("Geçersiz sayfa sırası.")
            sess.snapshot_for_undo()
            sess.doc.select(indices)
            return self.describe_session(sess)

    def rotate_page(self, doc_id: str, page_num: int, delta: int = 90) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            page.set_rotation((page.rotation + delta) % 360)
            return self.describe_session(sess)

    def delete_page(self, doc_id: str, page_num: int) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            if len(sess.doc) <= 1:
                raise ValueError("Belgedeki son sayfa silinemez.")
            sess.snapshot_for_undo()
            sess.doc.delete_page(page_num - 1)
            return self.describe_session(sess)

    def duplicate_page(self, doc_id: str, page_num: int) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            idx = page_num - 1
            sess.doc.copy_page(idx, to=idx + 1)
            return self.describe_session(sess)

    def insert_blank_page(self, doc_id: str, after_page: int) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            ref_rect = sess.doc[max(0, min(after_page - 1, len(sess.doc) - 1))].rect
            sess.doc.new_page(pno=after_page, width=ref_rect.width, height=ref_rect.height)
            return self.describe_session(sess)

    def merge_pdf_bytes(self, doc_id: str, other_pdf_bytes: bytes, insert_at: Optional[int] = None) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            with fitz.open(stream=other_pdf_bytes, filetype="pdf") as other:
                if other.needs_pass:
                    raise ValueError("Eklenecek PDF şifreli, önce kilidini açın.")
                sess.snapshot_for_undo()
                pos = len(sess.doc) if insert_at is None else max(0, min(insert_at, len(sess.doc)))
                sess.doc.insert_pdf(other, start_at=pos)
            return self.describe_session(sess)

    def extract_pages_bytes(self, doc_id: str, pages_1based: list[int]) -> bytes:
        sess = self.get(doc_id)
        with sess.lock:
            out = fitz.open()
            try:
                for p in pages_1based:
                    if 1 <= p <= len(sess.doc):
                        out.insert_pdf(sess.doc, from_page=p - 1, to_page=p - 1)
                if len(out) == 0:
                    raise ValueError("Seçili sayfa yok.")
                return out.tobytes(garbage=4, deflate=True)
            finally:
                out.close()

    # -----------------------------------------------------------------------
    # Document Tools: Watermark, Page Numbers, Compress, Sanitize, Protect, Save
    # -----------------------------------------------------------------------
    def add_watermark_and_numbers(
        self,
        doc_id: str,
        *,
        watermark: str = "",
        opacity: float = 0.2,
        page_numbers: bool = False,
        header_text: str = "",
        footer_text: str = "",
    ) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            total = len(sess.doc)
            fontfile = _find_unicode_font(bold=False)
            fname = "tr_reg" if fontfile else "helv"
            for idx, page in enumerate(sess.doc):
                if fontfile:
                    page.insert_font(fontname=fname, fontfile=fontfile)
                rect = page.rect
                if watermark.strip():
                    fs = max(24, min(rect.width, rect.height) * 0.075)
                    center = fitz.Point(rect.width / 2, rect.height / 2)
                    origin = fitz.Point(center.x - (len(watermark) * fs * 0.26), center.y)
                    page.insert_text(
                        origin, watermark, fontsize=fs, fontname=fname,
                        color=(0.45, 0.45, 0.45), fill_opacity=max(0.05, min(0.85, opacity)),
                        morph=(center, fitz.Matrix(-38)),
                    )
                if header_text.strip():
                    page.insert_text(fitz.Point(36, 24), header_text, fontsize=9.5, fontname=fname, color=(0.35, 0.35, 0.35))
                if footer_text.strip():
                    page.insert_text(fitz.Point(36, rect.height - 18), footer_text, fontsize=9.5, fontname=fname, color=(0.35, 0.35, 0.35))
                if page_numbers:
                    lbl = f"{idx + 1} / {total}"
                    page.insert_text(fitz.Point(rect.width / 2 - 18, rect.height - 18), lbl, fontsize=10, fontname=fname, color=(0.35, 0.35, 0.35))
            return self.describe_session(sess)

    def compress_in_place(self, doc_id: str, level: str = "balanced") -> dict[str, Any]:
        sess = self.get(doc_id)
        presets = {"low": (200, 85), "balanced": (150, 70), "max": (110, 50)}
        dpi_lim, qual = presets.get(level, (150, 70))
        with sess.lock:
            before = len(sess.doc.tobytes(garbage=1))
            sess.snapshot_for_undo()
            seen: set[int] = set()
            for page in sess.doc:
                for img in page.get_images(full=True):
                    xref = img[0]
                    if xref in seen:
                        continue
                    seen.add(xref)
                    try:
                        base = sess.doc.extract_image(xref)
                        raw = base.get("image")
                        if not raw or len(raw) < 12_000:
                            continue
                        im = Image.open(io.BytesIO(raw)).convert("RGB")
                        max_d = dpi_lim * 10
                        if max(im.size) > max_d:
                            im.thumbnail((max_d, max_d), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        im.save(buf, format="JPEG", quality=qual, optimize=True)
                        new_b = buf.getvalue()
                        if len(new_b) < len(raw) * 0.92:
                            page.replace_image(xref, stream=new_b)
                    except Exception:
                        continue
            after = len(sess.doc.tobytes(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True))
            return {
                "before_bytes": before,
                "after_bytes": after,
                "saved_percent": round((1 - after / max(1, before)) * 100, 1),
                "doc": self.describe_session(sess),
            }

    def audit_session(self, doc_id: str) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            return audit_pdf_security(sess.doc)

    def sanitize_session(self, doc_id: str, strip_links: bool = False) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            res = sanitize_pdf_document(sess.doc, strip_links=strip_links)
            return {**res, "doc": self.describe_session(sess)}

    def update_metadata(self, doc_id: str, meta: dict[str, str]) -> dict[str, Any]:
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            allowed = {k: str(v) for k, v in meta.items() if k in ("title", "author", "subject", "keywords", "creator")}
            sess.doc.set_metadata(allowed)
            return self.describe_session(sess)

    def export_bytes(self, doc_id: str, *, password: Optional[str] = None) -> bytes:
        sess = self.get(doc_id)
        with sess.lock:
            if password:
                return sess.doc.tobytes(
                    garbage=4,
                    deflate=True,
                    encryption=fitz.PDF_ENCRYPT_AES_256,
                    user_pw=password,
                    owner_pw=password,
                    permissions=fitz.PDF_PERM_PRINT | fitz.PDF_PERM_ACCESSIBILITY,
                )
            return sess.doc.tobytes(garbage=4, deflate=True, clean=True)

    def save_to_disk(self, doc_id: str, target_path: Optional[str | Path] = None, *, password: Optional[str] = None) -> dict[str, Any]:
        """Atomically save PDF to disk (temp file + os.replace so crashes never corrupt files)."""
        sess = self.get(doc_id)
        with sess.lock:
            dest = Path(target_path).resolve() if target_path else sess.source_path
            if not dest:
                raise ValueError("Kaydetme yolu belirtilmedi (Farklı Kaydet kullanın).")
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = self.export_bytes(doc_id, password=password)
            tmp_file = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:6]}.tmp")
            try:
                tmp_file.write_bytes(data)
                os.replace(tmp_file, dest)
            except Exception:
                tmp_file.unlink(missing_ok=True)
                raise
            sess.source_path = dest
            sess.display_name = dest.name
            sess.dirty = False
            return {"saved": True, "path": str(dest), "size_bytes": len(data), "doc": self.describe_session(sess)}

    # -----------------------------------------------------------------------
    # Saved Local Signatures (stored privately in %LOCALAPPDATA%\myTools\pdfstudio\signatures)
    # -----------------------------------------------------------------------
    def list_signatures(self) -> list[dict[str, str]]:
        out = []
        for p in sorted(self.sig_dir.glob("*.png")):
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            out.append({"id": p.stem, "name": p.stem, "data_url": f"data:image/png;base64,{b64}"})
        return out

    def save_signature(self, name: str, data_url: str) -> dict[str, str]:
        if "," not in data_url:
            raise ValueError("Geçersiz imza görseli.")
        raw = base64.b64decode(data_url.split(",", 1)[1])
        # Re-encode through Pillow to guarantee a clean, valid PNG (blocks polyglot/malicious payloads!)
        im = Image.open(io.BytesIO(raw)).convert("RGBA")
        im.thumbnail((800, 320), Image.Resampling.LANCZOS)
        sid = safe_filename(name or f"imza_{uuid.uuid4().hex[:4]}", max_len=40, default="imza")
        out = self.sig_dir / f"{sid}.png"
        im.save(out, format="PNG")
        b64 = base64.b64encode(out.read_bytes()).decode("ascii")
        return {"id": sid, "name": sid, "data_url": f"data:image/png;base64,{b64}"}

    def delete_signature(self, sig_id: str) -> bool:
        safe = safe_filename(sig_id, max_len=40)
        p = self.sig_dir / f"{safe}.png"
        if p.is_file():
            p.unlink()
            return True
        return False
