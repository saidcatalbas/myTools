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

from .fonts import get_font_registry, inspect_line_font, list_document_fonts, resolve_font_for_page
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


def _find_unicode_font(
    bold: bool = False,
    italic: bool = False,
    serif: bool = False,
    mono: bool = False,
) -> Optional[str]:
    """Locate a Windows TrueType font with full Turkish Unicode glyph support."""
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if mono:
        if bold and italic:
            candidates = ["consolaz.ttf", "consolab.ttf", "consola.ttf"]
        elif bold:
            candidates = ["consolab.ttf", "consola.ttf"]
        elif italic:
            candidates = ["consolai.ttf", "consola.ttf"]
        else:
            candidates = ["consola.ttf", "lucon.ttf"]
    elif serif:
        if bold and italic:
            candidates = ["timesbi.ttf", "georgiab.ttf", "timesbd.ttf", "times.ttf"]
        elif bold:
            candidates = ["timesbd.ttf", "georgiab.ttf", "times.ttf"]
        elif italic:
            candidates = ["timesi.ttf", "georgiai.ttf", "times.ttf"]
        else:
            candidates = ["times.ttf", "georgia.ttf", "cambria.ttc"]
    else:
        if bold and italic:
            candidates = ["segoeuiz.ttf", "arialbi.ttf", "calibriz.ttf", "segoeuib.ttf", "arialbd.ttf"]
        elif bold:
            candidates = ["segoeuib.ttf", "arialbd.ttf", "calibrib.ttf", "tahomabd.ttf"]
        elif italic:
            candidates = ["segoeuii.ttf", "ariali.ttf", "calibrii.ttf", "segoeui.ttf"]
        else:
            candidates = ["segoeui.ttf", "arial.ttf", "calibri.ttf", "tahoma.ttf"]
    for name in candidates:
        p = win_fonts / name
        if p.is_file():
            return str(p)
    return None


def _int_color_to_hex(color_int: int) -> str:
    r = (color_int >> 16) & 255
    g = (color_int >> 8) & 255
    b = color_int & 255
    return f"#{r:02x}{g:02x}{b:02x}"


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


class SscDocEngine:
    """Thread-safe manager for open PDF documents and all interactive editing operations."""

    def __init__(self) -> None:
        self._sessions: dict[str, PdfSession] = {}
        self._global_lock = threading.RLock()
        self.data_dir = get_app_data_dir("sscdoctool")
        self.sig_dir = self.data_dir / "signatures"
        self.sig_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="sscdoctool_sess_", dir=str(self.data_dir)))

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

    def create_tour_sample(self) -> dict[str, Any]:
        """Generate a clean 2-page Turkish interactive demo PDF for the onboarding tour."""
        doc = fitz.open()
        p1 = doc.new_page(width=595, height=842)

        font_reg = _find_unicode_font(bold=False)
        font_bold = _find_unicode_font(bold=True)
        fn_reg = "tr_reg" if font_reg else "helv"
        fn_bold = "tr_bold" if font_bold else "helv"
        if font_reg:
            p1.insert_font(fontname=fn_reg, fontfile=font_reg)
        if font_bold:
            p1.insert_font(fontname=fn_bold, fontfile=font_bold)

        # Header banner
        p1.draw_rect(fitz.Rect(42, 42, 553, 128), color=(0.31, 0.27, 0.90), fill=(0.93, 0.94, 1.0), width=1.2)
        p1.insert_text(fitz.Point(62, 82), "sscDocTool — Etkileşimli Deneme Belgesi", fontsize=19, fontname=fn_bold, color=(0.18, 0.17, 0.56))
        p1.insert_text(fitz.Point(62, 108), "Bu belge üzerinde tüm düzenleme araçlarını güvenle test edebilirsiniz.", fontsize=11, fontname=fn_reg, color=(0.30, 0.34, 0.48))

        # Section 1: Editable text demo on tinted background
        p1.insert_text(fitz.Point(48, 168), "1. Doğrudan Metin Düzenleme Denemesi", fontsize=13.5, fontname=fn_bold, color=(0.08, 0.11, 0.20))
        p1.draw_rect(fitz.Rect(48, 180, 547, 232), color=(0.78, 0.83, 0.94), fill=(0.96, 0.97, 1.0), width=0.8)
        p1.insert_text(fitz.Point(64, 212), "Merhaba benim adım Said.", fontsize=15, fontname=fn_bold, color=(0.11, 0.20, 0.52))
        p1.insert_text(fitz.Point(48, 254), "İpucu: Üstten 'Metin Düzenle' aracını seçin (veya yazıya çift tıklayın) ve 'Merhaba Said ben!' yapın.", fontsize=10.5, fontname=fn_reg, color=(0.33, 0.38, 0.48))

        # Section 2: Permanent redaction demo
        p1.insert_text(fitz.Point(48, 304), "2. Kalıcı Sansürleme (Redaksiyon) Denemesi", fontsize=13.5, fontname=fn_bold, color=(0.08, 0.11, 0.20))
        p1.draw_rect(fitz.Rect(48, 316, 547, 368), color=(0.95, 0.78, 0.78), fill=(1.0, 0.96, 0.96), width=0.8)
        p1.insert_text(fitz.Point(64, 348), "ÖRNEK GİZLİ KOD: TR-2026-9876-5432", fontsize=13, fontname=fn_bold, color=(0.72, 0.12, 0.12))
        p1.insert_text(fitz.Point(48, 388), "İpucu: 'Sansürle' aracıyla üzerini seçin; altındaki metin kopyalanamaz şekilde kalıcı yok edilir.", fontsize=10.5, fontname=fn_reg, color=(0.33, 0.38, 0.48))

        # Section 3: Fillable AcroForm field
        p1.insert_text(fitz.Point(48, 438), "3. Etkileşimli Form Alanı", fontsize=13.5, fontname=fn_bold, color=(0.08, 0.11, 0.20))
        p1.insert_text(fitz.Point(48, 468), "Ad Soyad:", fontsize=11.5, fontname=fn_reg, color=(0.15, 0.18, 0.25))
        w = fitz.Widget()
        w.field_name = "ad_soyad"
        w.field_label = "Ad Soyad"
        w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
        w.rect = fitz.Rect(120, 452, 380, 478)
        w.field_value = "S. Said Çatalbaş"
        p1.add_widget(w)

        # Section 4: Signature area
        p1.insert_text(fitz.Point(48, 535), "4. Dijital İmza & Damga Alanı", fontsize=13.5, fontname=fn_bold, color=(0.08, 0.11, 0.20))
        p1.draw_rect(fitz.Rect(48, 550, 320, 645), color=(0.65, 0.70, 0.80), dashes="[4 4]", width=1.0)
        p1.insert_text(fitz.Point(128, 602), "İmza Alanı", fontsize=11, fontname=fn_reg, color=(0.55, 0.60, 0.70))

        # Footer note
        p1.insert_text(fitz.Point(48, 795), "sscDocTool — %100 Yerel ve Güvenli Kişisel PDF Editörü", fontsize=9.5, fontname=fn_reg, color=(0.45, 0.50, 0.60))

        # Page 2 for page-organization / reordering / TOC demo
        p2 = doc.new_page(width=595, height=842)
        if font_reg:
            p2.insert_font(fontname=fn_reg, fontfile=font_reg)
        if font_bold:
            p2.insert_font(fontname=fn_bold, fontfile=font_bold)
        p2.insert_text(fitz.Point(48, 86), "Sayfa 2 — Sayfa Yönetimi & Güvenlik", fontsize=17, fontname=fn_bold, color=(0.18, 0.17, 0.56))
        p2.insert_text(fitz.Point(48, 124), "• Sol paneldeki küçük önizlemeleri sürükleyip bırakarak sayfa sırasını değiştirebilirsiniz.", fontsize=11.5, fontname=fn_reg, color=(0.15, 0.18, 0.25))
        p2.insert_text(fitz.Point(48, 152), "• Üstteki 'Güvenlik' kalkanından gömülü JavaScript, gizli ek ve metadata denetimi yapabilirsiniz.", fontsize=11.5, fontname=fn_reg, color=(0.15, 0.18, 0.25))
        p2.insert_text(fitz.Point(48, 180), "• Alttaki yüzen çubuktan Gece / Sepya okuma modlarına anında geçebilirsiniz.", fontsize=11.5, fontname=fn_reg, color=(0.15, 0.18, 0.25))

        doc.set_toc([
            [1, "1. Etkileşimli Düzenleme (Sayfa 1)", 1],
            [1, "2. Sayfa Yönetimi & Güvenlik (Sayfa 2)", 2],
        ])

        doc_id = uuid.uuid4().hex[:12]
        sess = PdfSession(doc_id=doc_id, doc=doc, display_name="Tanitim_Deneme.pdf", dirty=False)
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
                txt = sess.doc[idx].get_text("text").replace("\u00a0", " ")
                return {"page": page_num, "text": txt}
            parts = [f"## Sayfa {i + 1}\n\n{p.get_text('text').replace(chr(160), ' ').strip()}" for i, p in enumerate(sess.doc)]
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
    # Direct In-Place PDF Text Extraction, Editing & Find-and-Replace
    # -----------------------------------------------------------------------
    def get_page_text_lines(self, doc_id: str, page_num: int) -> list[dict[str, Any]]:
        """Extract all editable text lines on a page with exact geometry, baseline, and style."""
        sess = self.get(doc_id)
        with sess.lock:
            if sess.doc.is_encrypted:
                raise ValueError("Belge şifreli.")
            page = sess.doc[page_num - 1]
            pr = page.rect
            pw = max(1.0, pr.width)
            ph = max(1.0, pr.height)
            raw = page.get_text("dict")
            lines_out: list[dict[str, Any]] = []
            inspect_cache: dict[tuple[str, bool, bool, bool, bool], dict[str, Any]] = {}
            line_idx = 0
            for blk in raw.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    spans = [s for s in ln.get("spans", []) if s.get("text", "")]
                    if not spans:
                        continue
                    joined = "".join(s["text"] for s in spans).replace("\u00a0", " ")
                    if not joined.strip():
                        continue
                    # Pick dominant span (most non-whitespace chars) for style inheritance
                    dom = max(spans, key=lambda s: len(s["text"].strip()))
                    bbox = ln["bbox"]
                    origin = dom.get("origin") or (bbox[0], bbox[3])
                    raw_font = dom.get("font") or ""
                    font_low = raw_font.lower()
                    flags = int(dom.get("flags") or 0)
                    bold = bool(flags & 16) or any(k in font_low for k in ("bold", "black", "heavy", "demi", "semibold"))
                    italic = bool(flags & 2) or any(k in font_low for k in ("italic", "oblique", "slant"))
                    mono = bool(flags & 8) or any(k in font_low for k in ("mono", "courier", "consola", "code"))
                    serif = (not mono) and (bool(flags & 4) or any(k in font_low for k in ("times", "serif", "georgia", "cambria", "garamond", "palatino", "antiqua", "bookman", "constantia")))
                    ckey = (raw_font, bold, italic, serif, mono)
                    fmatch = inspect_cache.get(ckey)
                    if fmatch is None:
                        fmatch = inspect_line_font(page, raw_font, bold=bold, italic=italic, serif=serif, mono=mono)
                        inspect_cache[ckey] = fmatch
                    lines_out.append({
                        "id": line_idx,
                        "text": joined,
                        "x0_pct": round(bbox[0] / pw, 6),
                        "y0_pct": round(bbox[1] / ph, 6),
                        "x1_pct": round(bbox[2] / pw, 6),
                        "y1_pct": round(bbox[3] / ph, 6),
                        "origin_x_pct": round(origin[0] / pw, 6),
                        "origin_y_pct": round(origin[1] / ph, 6),
                        "font_size": round(float(dom.get("size") or 12.0), 1),
                        "color": _int_color_to_hex(int(dom.get("color") or 0)),
                        "bold": bold,
                        "italic": italic,
                        "serif": serif,
                        "mono": mono,
                        "font_name": raw_font,
                        "font_display": fmatch["font_display"],
                        "matched_family": fmatch["matched_family"],
                        "match_source": fmatch["match_source"],
                        "match_label": fmatch["match_label"],
                    })
                    line_idx += 1
            return lines_out

    def get_doc_fonts(self, doc_id: str) -> list[dict[str, Any]]:
        """List all fonts detected in the open PDF along with embedded/system match info."""
        sess = self.get(doc_id)
        with sess.lock:
            if sess.doc.is_encrypted:
                return []
            return list_document_fonts(sess.doc)

    def _insert_styled_text(
        self,
        page: fitz.Page,
        *,
        origin_x: float,
        origin_y: float,
        text: str,
        font_size: float,
        color: str,
        bold: bool = False,
        italic: bool = False,
        serif: bool = False,
        mono: bool = False,
        font_family: Optional[str] = None,
        pdf_font_name: str = "",
        style_changed: bool = False,
        resolved_font: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        if not text:
            return {"matched_name": "", "source": "none"}
        res = resolved_font or resolve_font_for_page(
            page,
            text,
            requested_family=font_family,
            pdf_font_name=pdf_font_name,
            bold=bold,
            italic=italic,
            serif=serif,
            mono=mono,
            style_changed=style_changed,
        )
        fname = res["fontname"]
        if res.get("fontbuffer"):
            page.insert_font(fontname=fname, fontbuffer=res["fontbuffer"])
        elif res.get("fontfile"):
            page.insert_font(fontname=fname, fontfile=res["fontfile"])
        else:
            fname = "helv"

        rgb = _hex_to_rgb01(color)
        lines = text.splitlines()
        line_h = font_size * 1.28
        for i, ln_text in enumerate(lines):
            if ln_text:
                page.insert_text(
                    fitz.Point(origin_x, origin_y + i * line_h),
                    ln_text,
                    fontsize=font_size,
                    fontname=fname,
                    color=rgb,
                )
        return {"matched_name": res["matched_name"], "source": res["source"]}

    def edit_text_region(
        self,
        doc_id: str,
        page_num: int,
        *,
        x0_pct: float,
        y0_pct: float,
        x1_pct: float,
        y1_pct: float,
        new_text: str,
        font_size: float = 12.0,
        color: str = "#111111",
        bold: bool = False,
        italic: bool = False,
        serif: bool = False,
        mono: bool = False,
        font_family: Optional[str] = None,
        pdf_font_name: str = "",
        original_bold: Optional[bool] = None,
        original_italic: Optional[bool] = None,
        origin_x_pct: Optional[float] = None,
        origin_y_pct: Optional[float] = None,
    ) -> dict[str, Any]:
        """Surgically replace existing PDF text while preserving exact font (3-tier), graphics, shading, and images."""
        sess = self.get(doc_id)
        with sess.lock:
            sess.snapshot_for_undo()
            page = sess.doc[page_num - 1]
            pr = page.rect
            x0 = min(x0_pct, x1_pct) * pr.width
            y0 = min(y0_pct, y1_pct) * pr.height
            x1 = max(x0_pct, x1_pct) * pr.width
            y1 = max(y0_pct, y1_pct) * pr.height

            # Resolve font BEFORE redacting so embedded PDF fonts remain extractable even if last line using them
            style_changed = (
                (original_bold is not None and bool(original_bold) != bool(bold))
                or (original_italic is not None and bool(original_italic) != bool(italic))
            )
            pre_resolved = None
            if new_text.strip():
                pre_resolved = resolve_font_for_page(
                    page,
                    new_text,
                    requested_family=font_family,
                    pdf_font_name=pdf_font_name,
                    bold=bold,
                    italic=italic,
                    serif=serif,
                    mono=mono,
                    style_changed=style_changed,
                )

            # Tighten vertical edge slightly when tall enough so adjacent tightly-spaced lines are never clipped
            inset_y = 0.6 if (y1 - y0) > 6.0 else 0.0
            redact_rect = fitz.Rect(max(0.0, x0 - 0.5), y0 + inset_y, min(pr.width, x1 + 0.5), y1 - inset_y)
            page.add_redact_annot(redact_rect, fill=False)
            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=fitz.PDF_REDACT_LINE_ART_NONE,
            )

            font_used = {"matched_name": "", "source": "none"}
            if new_text.strip():
                ox = (origin_x_pct * pr.width) if origin_x_pct is not None else x0
                oy = (origin_y_pct * pr.height) if origin_y_pct is not None else (y0 + font_size * 0.88)
                font_used = self._insert_styled_text(
                    page,
                    origin_x=ox,
                    origin_y=oy,
                    text=new_text,
                    font_size=font_size,
                    color=color,
                    bold=bold,
                    italic=italic,
                    serif=serif,
                    mono=mono,
                    font_family=font_family,
                    pdf_font_name=pdf_font_name,
                    style_changed=style_changed,
                    resolved_font=pre_resolved,
                )
            info = self.describe_session(sess)
            info["font_used"] = font_used
            return info

    def find_and_replace_text(
        self,
        doc_id: str,
        find_text: str,
        replace_text: str,
        *,
        page_num: Optional[int] = None,
        case_sensitive: bool = False,
    ) -> dict[str, Any]:
        """Replace matching text on one page or across the entire PDF while keeping original formatting & background."""
        import re as _re

        needle = find_text
        if not needle:
            raise ValueError("Aranacak metin boş olamaz.")
        sess = self.get(doc_id)
        with sess.lock:
            if sess.doc.is_encrypted:
                raise ValueError("Belge şifreli.")
            target_pages = [page_num] if page_num else list(range(1, len(sess.doc) + 1))
            flags = 0 if case_sensitive else _re.IGNORECASE
            pattern = _re.compile(_re.escape(needle), flags)

            # Inspect matches first before creating an undo snapshot
            plan: list[tuple[int, list[dict[str, Any]]]] = []
            total_replacements = 0
            for pno in target_pages:
                lines = self.get_page_text_lines(doc_id, pno)
                page_edits = []
                for ln in lines:
                    new_str, cnt = pattern.subn(lambda _: replace_text, ln["text"])
                    if cnt > 0:
                        page_edits.append({**ln, "new_text": new_str, "count": cnt})
                        total_replacements += cnt
                if page_edits:
                    plan.append((pno, page_edits))

            if total_replacements == 0:
                return {"replaced_count": 0, "pages_affected": 0, "doc": self.describe_session(sess)}

            sess.snapshot_for_undo()
            for pno, page_edits in plan:
                page = sess.doc[pno - 1]
                pr = page.rect
                # Pre-resolve fonts BEFORE redacting so embedded PDF fonts remain intact
                resolved_list: list[Optional[dict[str, Any]]] = []
                for ed in page_edits:
                    if ed["new_text"].strip():
                        resolved_list.append(resolve_font_for_page(
                            page,
                            ed["new_text"],
                            pdf_font_name=ed.get("font_name") or "",
                            bold=ed["bold"],
                            italic=ed["italic"],
                            serif=ed["serif"],
                            mono=ed["mono"],
                            style_changed=False,
                        ))
                    else:
                        resolved_list.append(None)
                for ed in page_edits:
                    x0 = ed["x0_pct"] * pr.width
                    y0 = ed["y0_pct"] * pr.height
                    x1 = ed["x1_pct"] * pr.width
                    y1 = ed["y1_pct"] * pr.height
                    inset_y = 0.6 if (y1 - y0) > 6.0 else 0.0
                    r_rect = fitz.Rect(max(0.0, x0 - 0.5), y0 + inset_y, min(pr.width, x1 + 0.5), y1 - inset_y)
                    page.add_redact_annot(r_rect, fill=False)
                page.apply_redactions(
                    images=fitz.PDF_REDACT_IMAGE_NONE,
                    graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                )
                for ed, pre_res in zip(page_edits, resolved_list):
                    if ed["new_text"].strip():
                        self._insert_styled_text(
                            page,
                            origin_x=ed["origin_x_pct"] * pr.width,
                            origin_y=ed["origin_y_pct"] * pr.height,
                            text=ed["new_text"],
                            font_size=ed["font_size"],
                            color=ed["color"],
                            bold=ed["bold"],
                            italic=ed["italic"],
                            serif=ed["serif"],
                            mono=ed["mono"],
                            pdf_font_name=ed.get("font_name") or "",
                            resolved_font=pre_res,
                        )
            return {
                "replaced_count": total_replacements,
                "pages_affected": len(plan),
                "doc": self.describe_session(sess),
            }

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
        italic: bool = False,
        font_family: Optional[str] = None,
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

            # Optional whiteout box underneath (for "cover & replace existing text")
            if bg_whiteout and width_pct > 0 and height_pct > 0:
                box = fitz.Rect(x, y, x + width_pct * pr.width, y + height_pct * pr.height)
                page.draw_rect(box, color=(1, 1, 1), fill=(1, 1, 1))

            self._insert_styled_text(
                page,
                origin_x=x,
                origin_y=y + font_size,
                text=text,
                font_size=font_size,
                color=color,
                bold=bold,
                italic=italic,
                font_family=font_family,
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
    # Saved Local Signatures (stored privately in %LOCALAPPDATA%\myTools\sscdoctool\signatures)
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
