"""Multi-format Document Editor & Converter for sscDocTool (DOCX, Markdown, TXT, CSV, JSON, YAML, HTML, XLSX, Code)."""

from __future__ import annotations

import csv
import html as html_lib
import io
import json
import os
import re
import threading
import tomllib
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import docx
import markdown as md_lib
import openpyxl
import pymupdf as fitz
import yaml

from mytools_common.text_utils import safe_filename

TEXT_EDITABLE_EXTS = {
    ".txt", ".md", ".markdown", ".docx", ".csv", ".tsv", ".json", ".yaml", ".yml",
    ".toml", ".html", ".htm", ".xml", ".ini", ".cfg", ".log", ".env", ".rtf",
    ".py", ".js", ".ts", ".jsx", ".tsx", ".css", ".sql", ".ps1", ".sh", ".bat", ".c", ".cpp", ".h", ".java", ".rs", ".go",
    ".xlsx",
}


def _find_tr_font() -> Optional[str]:
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in ("segoeui.ttf", "arial.ttf", "calibri.ttf", "tahoma.ttf"):
        p = win_fonts / name
        if p.is_file():
            return str(p)
    return None


def _docx_bytes_to_markdown(raw: bytes) -> str:
    d = docx.Document(io.BytesIO(raw))
    lines: list[str] = []
    for para in d.paragraphs:
        txt = para.text.rstrip()
        if not txt:
            continue
        style = (para.style.name or "").lower() if para.style else ""
        if "heading 1" in style or "başlık 1" in style:
            lines.append(f"# {txt}")
        elif "heading 2" in style or "başlık 2" in style:
            lines.append(f"## {txt}")
        elif "heading 3" in style or "başlık 3" in style:
            lines.append(f"### {txt}")
        elif "list" in style or "madde" in style:
            lines.append(f"- {txt}")
        else:
            lines.append(txt)
    for table in d.tables:
        t_rows = [[cell.text.strip().replace("\n", " ") for cell in row.cells] for row in table.rows]
        if t_rows:
            lines.append("| " + " | ".join(t_rows[0]) + " |")
            lines.append("| " + " | ".join(["---"] * len(t_rows[0])) + " |")
            for r in t_rows[1:]:
                lines.append("| " + " | ".join(r) + " |")
    return "\n\n".join(lines)


def _markdown_to_docx_bytes(content: str) -> bytes:
    """Convert structured Markdown/plain text cleanly into a real Word .docx document."""
    d = docx.Document()
    blocks = content.splitlines()
    i = 0
    n = len(blocks)
    while i < n:
        line = blocks[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        # Detect Markdown table
        if stripped.startswith("|") and stripped.endswith("|") and i + 1 < n and re.match(r"^\|[\s:\-|]+\|$", blocks[i + 1].strip()):
            header_cells = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            body_rows: list[list[str]] = []
            while i < n and blocks[i].strip().startswith("|") and blocks[i].strip().endswith("|"):
                body_rows.append([c.strip() for c in blocks[i].strip().strip("|").split("|")])
                i += 1
            tbl = d.add_table(rows=1 + len(body_rows), cols=len(header_cells))
            tbl.style = "Table Grid"
            for ci, h in enumerate(header_cells):
                tbl.rows[0].cells[ci].text = h
            for ri, row_vals in enumerate(body_rows, start=1):
                for ci in range(min(len(header_cells), len(row_vals))):
                    tbl.rows[ri].cells[ci].text = row_vals[ci]
            continue

        if stripped.startswith("### "):
            d.add_heading(stripped[4:].strip(), level=3)
        elif stripped.startswith("## "):
            d.add_heading(stripped[3:].strip(), level=2)
        elif stripped.startswith("# "):
            d.add_heading(stripped[2:].strip(), level=1)
        elif stripped.startswith(("- ", "* ")):
            d.add_paragraph(stripped[2:].strip(), style="List Bullet")
        else:
            d.add_paragraph(line)
        i += 1

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _xlsx_bytes_to_csv_text(raw: bytes) -> str:
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    ws = wb.active
    buf = io.StringIO()
    writer = csv.writer(buf)
    for row in ws.iter_rows(values_only=True):
        if any(v is not None for v in row):
            writer.writerow(["" if v is None else v for v in row])
    return buf.getvalue()


def _csv_text_to_xlsx_bytes(text: str) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Veri"
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _render_text_to_pdf_bytes(title: str, content: str, kind: str) -> bytes:
    """Render Markdown / DOCX / Text / CSV / JSON / Code to a crisp Turkish-Unicode PDF."""
    if kind in ("md", "docx"):
        body_html = md_lib.markdown(content, extensions=["tables", "fenced_code", "nl2br"])
    elif kind == "html":
        # Strip scripts before rendering to PDF
        body_html = re.sub(r"<script[^>]*>.*?</script>", "", content, flags=re.S | re.I)
    elif kind in ("csv", "tsv", "xlsx"):
        delim = "\t" if kind == "tsv" else ","
        rows = list(csv.reader(io.StringIO(content), delimiter=delim))
        if rows:
            ths = "".join(f"<th>{html_lib.escape(c)}</th>" for c in rows[0])
            trs = []
            for r in rows[1:500]:
                trs.append("<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in r) + "</tr>")
            body_html = f"<h2>{html_lib.escape(title)}</h2><table><thead><tr>{ths}</tr></thead><tbody>{''.join(trs)}</tbody></table>"
        else:
            body_html = "<p>(Boş tablo)</p>"
    else:
        escaped = html_lib.escape(content)
        body_html = f"<pre style='white-space:pre-wrap;font-size:10pt'>{escaped}</pre>"

    font_path = _find_tr_font()
    font_face_css = ""
    font_family = "sans-serif"
    if font_path:
        font_uri = Path(font_path).as_uri()
        font_face_css = f"@font-face {{ font-family: 'TrDocFont'; src: url('{font_uri}'); }}"
        font_family = "'TrDocFont', sans-serif"

    full_html = f"""<html><head><meta charset="utf-8"><style>
      {font_face_css}
      body {{ font-family: {font_family}; font-size: 10.8pt; line-height: 1.55; color: #111827; }}
      h1 {{ font-size: 17pt; margin-bottom: 8pt; }}
      h2 {{ font-size: 13.5pt; margin-top: 12pt; margin-bottom: 6pt; }}
      h3 {{ font-size: 11.5pt; margin-top: 10pt; }}
      pre, code {{ font-family: {font_family}; background: #f3f4f6; padding: 2pt 4pt; border-radius: 3pt; }}
      pre {{ padding: 8pt; }}
      table {{ border-collapse: collapse; width: 100%; margin: 8pt 0; font-size: 9.5pt; }}
      th, td {{ border: 0.6pt solid #cbd5e1; padding: 5pt 7pt; text-align: left; }}
      th {{ background: #f1f5f9; font-weight: bold; }}
      blockquote {{ border-left: 3pt solid #9a6b12; padding-left: 10pt; color: #57554f; margin: 8pt 0; }}
    </style></head><body>{body_html}</body></html>"""

    buf = io.BytesIO()
    story = fitz.Story(html=full_html)
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (42, 42, -42, -42)
    writer = fitz.DocumentWriter(buf)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()


def _detect_kind(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".docx":
        return "docx"
    if ext in (".md", ".markdown"):
        return "md"
    if ext == ".xlsx":
        return "xlsx"
    if ext == ".csv":
        return "csv"
    if ext == ".tsv":
        return "tsv"
    if ext == ".json":
        return "json"
    if ext in (".yaml", ".yml"):
        return "yaml"
    if ext == ".toml":
        return "toml"
    if ext in (".html", ".htm"):
        return "html"
    if ext == ".txt":
        return "txt"
    return "code"


@dataclass
class TextDocSession:
    tdoc_id: str
    name: str
    kind: str  # docx | md | txt | csv | tsv | xlsx | json | yaml | toml | html | code
    content: str
    source_path: Optional[Path] = None
    dirty: bool = False
    lock: threading.RLock = field(default_factory=threading.RLock)


class TextDocumentManager:
    """In-memory session manager for opening, editing, previewing, converting, and saving non-PDF documents."""

    def __init__(self) -> None:
        self._docs: dict[str, TextDocSession] = {}
        self._lock = threading.RLock()

    def get(self, tdoc_id: str) -> TextDocSession:
        with self._lock:
            s = self._docs.get(tdoc_id)
            if not s:
                raise KeyError(f"Açık metin belgesi bulunamadı: {tdoc_id}")
            return s

    def list_docs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self.describe(s, include_content=False) for s in self._docs.values()]

    def close(self, tdoc_id: str) -> bool:
        with self._lock:
            return self._docs.pop(tdoc_id, None) is not None

    def open_path(self, path: str | Path) -> dict[str, Any]:
        p = Path(path).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Belge bulunamadı: {p}")
        raw = p.read_bytes()
        return self.open_bytes(raw, filename=p.name, source_path=p)

    def open_bytes(self, raw: bytes, filename: str, source_path: Optional[Path] = None) -> dict[str, Any]:
        kind = _detect_kind(filename)
        if kind == "docx":
            content = _docx_bytes_to_markdown(raw)
        elif kind == "xlsx":
            content = _xlsx_bytes_to_csv_text(raw)
        else:
            content = raw.decode("utf-8-sig", errors="replace")

        tdoc_id = "txt_" + uuid.uuid4().hex[:10]
        sess = TextDocSession(
            tdoc_id=tdoc_id,
            name=safe_filename(filename, default="belge.txt"),
            kind=kind,
            content=content,
            source_path=source_path,
            dirty=False,
        )
        with self._lock:
            self._docs[tdoc_id] = sess
        return self.describe(sess, include_content=True)

    def create_new(self, title: str = "Yeni_Not.md", kind: str = "md", content: str = "") -> dict[str, Any]:
        fname = safe_filename(title, default="Yeni_Belge")
        ext_map = {"md": ".md", "docx": ".docx", "txt": ".txt", "json": ".json", "csv": ".csv", "html": ".html"}
        if not Path(fname).suffix:
            fname += ext_map.get(kind, ".md")
        tdoc_id = "txt_" + uuid.uuid4().hex[:10]
        sess = TextDocSession(
            tdoc_id=tdoc_id,
            name=fname,
            kind=_detect_kind(fname),
            content=content,
            dirty=True,
        )
        with self._lock:
            self._docs[tdoc_id] = sess
        return self.describe(sess, include_content=True)

    def update_content(self, tdoc_id: str, content: str) -> dict[str, Any]:
        sess = self.get(tdoc_id)
        with sess.lock:
            sess.content = content
            sess.dirty = True
            return self.describe(sess, include_content=False)

    def format_content(self, tdoc_id: str) -> dict[str, Any]:
        """Pretty-format JSON, YAML, or normalize whitespace cleanly."""
        sess = self.get(tdoc_id)
        with sess.lock:
            if sess.kind == "json":
                parsed = json.loads(sess.content)
                sess.content = json.dumps(parsed, indent=2, ensure_ascii=False)
            elif sess.kind == "yaml":
                parsed = yaml.safe_load(sess.content)
                sess.content = yaml.safe_dump(parsed, allow_unicode=True, sort_keys=False)
            elif sess.kind == "toml":
                parsed = tomllib.loads(sess.content)
                sess.content = json.dumps(parsed, indent=2, ensure_ascii=False)
            else:
                sess.content = "\n".join(ln.rstrip() for ln in sess.content.splitlines()) + "\n"
            sess.dirty = True
            return self.describe(sess, include_content=True)

    def render_preview_html(self, tdoc_id: str) -> str:
        """Render safe static HTML preview (meant for sandboxed iframe with ZERO script privileges)."""
        sess = self.get(tdoc_id)
        with sess.lock:
            if sess.kind in ("md", "docx"):
                body = md_lib.markdown(sess.content or "", extensions=["tables", "fenced_code", "nl2br"])
            elif sess.kind in ("csv", "tsv", "xlsx"):
                delim = "\t" if sess.kind == "tsv" else ","
                rows = list(csv.reader(io.StringIO(sess.content or ""), delimiter=delim))
                if rows:
                    ths = "".join(f"<th>{html_lib.escape(c)}</th>" for c in rows[0])
                    trs = [
                        "<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in r) + "</tr>"
                        for r in rows[1:400]
                    ]
                    body = f"<table><thead><tr>{ths}</tr></thead><tbody>{''.join(trs)}</tbody></table>"
                else:
                    body = "<p>(Boş tablo)</p>"
            elif sess.kind == "html":
                body = re.sub(r"<script[^>]*>.*?</script>", "", sess.content or "", flags=re.S | re.I)
            else:
                body = f"<pre>{html_lib.escape(sess.content or '')}</pre>"

        return f"""<!doctype html><html lang="tr"><head><meta charset="utf-8"><style>
        body{{font-family:'Segoe UI Variable Text','Segoe UI',system-ui,sans-serif;padding:24px 28px;margin:0;color:#ececef;background:#161618;line-height:1.65;font-size:13.5px}}
        h1,h2,h3{{font-family:'Georgia','Cambria',serif;color:#ececef;letter-spacing:-0.02em;margin-top:18px}}
        pre,code{{font-family:'Cascadia Mono',Consolas,monospace;background:#111113;border-radius:3px}}
        pre{{padding:12px;overflow:auto;white-space:pre-wrap;border:1px solid rgba(255,255,255,0.08)}} code{{padding:2px 5px}}
        table{{border-collapse:collapse;width:100%;margin:12px 0;font-size:12.5px}}
        th,td{{border-bottom:1px solid rgba(255,255,255,0.10);padding:8px 10px;text-align:left}}
        th{{color:#a1a1aa;font-size:11px;text-transform:uppercase;letter-spacing:0.06em}}
        blockquote{{border-left:2px solid #c9972c;margin:12px 0;padding:4px 14px;color:#a1a1aa}}
        </style></head><body>{body}</body></html>"""

    def export_as_bytes(self, tdoc_id: str, target_fmt: str) -> tuple[bytes, str, str]:
        """Export current document to target_fmt (pdf, docx, md, txt, html, json, csv, xlsx, yaml)."""
        sess = self.get(tdoc_id)
        fmt = target_fmt.lower().lstrip(".")
        stem = safe_filename(Path(sess.name).stem, default="belge")
        with sess.lock:
            if fmt == "pdf":
                return _render_text_to_pdf_bytes(stem, sess.content, sess.kind), f"{stem}.pdf", "application/pdf"
            if fmt == "docx":
                return _markdown_to_docx_bytes(sess.content), f"{stem}.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            if fmt == "html":
                return self.render_preview_html(tdoc_id).encode("utf-8"), f"{stem}.html", "text/html; charset=utf-8"
            if fmt == "xlsx":
                return _csv_text_to_xlsx_bytes(sess.content), f"{stem}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            if fmt in ("md", "txt", "csv", "tsv", "json", "yaml", "yml"):
                return sess.content.encode("utf-8"), f"{stem}.{fmt}", "text/plain; charset=utf-8"
            raise ValueError(f"Desteklenmeyen hedef belge formatı: {fmt}")

    def save_to_disk(self, tdoc_id: str, target_path: Optional[str | Path] = None) -> dict[str, Any]:
        sess = self.get(tdoc_id)
        with sess.lock:
            dest = Path(target_path).resolve() if target_path else sess.source_path
            if not dest:
                raise ValueError("Kaydetme yolu belirtilmedi (Farklı Kaydet kullanın).")
            dest.parent.mkdir(parents=True, exist_ok=True)
            ext = dest.suffix.lower().lstrip(".") or sess.kind
            if ext == "docx":
                data = _markdown_to_docx_bytes(sess.content)
            elif ext == "xlsx":
                data = _csv_text_to_xlsx_bytes(sess.content)
            elif ext == "pdf":
                data = _render_text_to_pdf_bytes(dest.stem, sess.content, sess.kind)
            else:
                data = sess.content.encode("utf-8")

            tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:6]}.tmp")
            try:
                tmp.write_bytes(data)
                os.replace(tmp, dest)
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
            sess.source_path = dest
            sess.name = dest.name
            sess.kind = _detect_kind(dest.name)
            sess.dirty = False
            return {"saved": True, "path": str(dest), "size_bytes": len(data), "tdoc": self.describe(sess, include_content=False)}

    def describe(self, sess: TextDocSession, include_content: bool = True) -> dict[str, Any]:
        with sess.lock:
            lines = sess.content.splitlines()
            words = len(re.findall(r"\S+", sess.content))
            out: dict[str, Any] = {
                "doc_id": sess.tdoc_id,
                "doc_category": "text",
                "name": sess.name,
                "kind": sess.kind,
                "source_path": str(sess.source_path) if sess.source_path else None,
                "dirty": sess.dirty,
                "line_count": len(lines),
                "word_count": words,
                "char_count": len(sess.content),
            }
            if include_content:
                out["content"] = sess.content
                out["preview_html"] = self.render_preview_html(sess.tdoc_id)
            return out
