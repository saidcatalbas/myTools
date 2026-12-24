"""Data & Document conversion operations (CSV/JSON/XLSX/YAML/TOML/MD/HTML/DOCX/PDF)."""

from __future__ import annotations

import csv
import json
import tomllib
from pathlib import Path
from typing import Any

import docx
import pymupdf as fitz
import markdown as md_lib
import openpyxl
import yaml


def _read_tabular(path: Path) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    if ext == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except Exception:
                dialect = csv.excel
            return [dict(row) for row in csv.DictReader(f, dialect=dialect)]
    if ext == ".tsv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return [dict(row) for row in csv.DictReader(f, delimiter="\t")]
    if ext == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item if isinstance(item, dict) else {"value": item} for item in data]
        if isinstance(data, dict):
            # If dict has a single list value of dicts, unwrap it; else single row
            for v in data.values():
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    return v
            return [data]
        return [{"value": data}]
    if ext in (".yaml", ".yml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item if isinstance(item, dict) else {"value": item} for item in data]
        return [data] if isinstance(data, dict) else [{"value": data}]
    if ext == ".toml":
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        return [data]
    if ext == ".xlsx":
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h) if h is not None else f"col_{i+1}" for i, h in enumerate(rows[0])]
        out = []
        for r in rows[1:]:
            if all(v is None for v in r):
                continue
            out.append({headers[i]: (r[i] if i < len(r) else None) for i in range(len(headers))})
        return out
    raise ValueError(f"Desteklenmeyen veri formatı: {ext}")


def _write_tabular(rows: list[dict[str, Any]], out_path: Path, target_fmt: str) -> None:
    fmt = target_fmt.lower().lstrip(".")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    headers: list[str] = []
    for r in rows:
        for k in r.keys():
            if k not in headers:
                headers.append(str(k))

    if fmt == "json":
        out_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    elif fmt in ("yaml", "yml"):
        out_path.write_text(yaml.safe_dump(rows, allow_unicode=True, sort_keys=False), encoding="utf-8")
    elif fmt == "csv":
        with out_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            for r in rows:
                writer.writerow({k: r.get(k, "") for k in headers})
    elif fmt == "tsv":
        with out_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=headers, delimiter="\t")
            writer.writeheader()
            for r in rows:
                writer.writerow({k: r.get(k, "") for k in headers})
    elif fmt == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Veri"
        ws.append(headers)
        for r in rows:
            ws.append([r.get(k) for k in headers])
        wb.save(out_path)
    elif fmt in ("md", "markdown"):
        if not headers:
            out_path.write_text("", encoding="utf-8")
            return
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ]
        for r in rows:
            vals = [str(r.get(k, "")).replace("|", "\\|").replace("\n", " ") for k in headers]
            lines.append("| " + " | ".join(vals) + " |")
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif fmt == "html":
        ths = "".join(f"<th>{h}</th>" for h in headers)
        trs = []
        for r in rows:
            tds = "".join(f"<td>{r.get(k, '')}</td>" for k in headers)
            trs.append(f"<tr>{tds}</tr>")
        html = f"""<!doctype html><html lang="tr"><head><meta charset="utf-8">
<style>body{{font-family:Segoe UI,sans-serif;padding:24px;background:#0f1420;color:#e8edf7}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #2a3650;padding:8px 12px;text-align:left}}
th{{background:#1a2338}}tr:nth-child(even){{background:#131a2a}}</style></head>
<body><table><thead><tr>{ths}</tr></thead><tbody>{''.join(trs)}</tbody></table></body></html>"""
        out_path.write_text(html, encoding="utf-8")
    else:
        raise ValueError(f"Desteklenmeyen hedef format: {fmt}")


def convert_data_file(input_path: str | Path, output_path: str | Path, target_format: str | None = None) -> dict[str, Any]:
    src = Path(input_path)
    out = Path(output_path)
    fmt = (target_format or out.suffix.lstrip(".")).lower()

    # Special document conversions (with full Turkish Unicode PDF & DOCX support)
    src_ext = src.suffix.lower()
    if src_ext in (".md", ".markdown") and fmt == "html":
        return markdown_to_html(src, out)
    if src_ext == ".docx" and fmt in ("txt", "md", "markdown"):
        return docx_to_text(src, out, as_markdown=(fmt in ("md", "markdown")))
    if src_ext in (".md", ".markdown", ".txt") and fmt == "docx":
        from .doc_editor import _markdown_to_docx_bytes

        out.parent.mkdir(parents=True, exist_ok=True)
        raw_docx = _markdown_to_docx_bytes(src.read_text(encoding="utf-8-sig", errors="replace"))
        out.write_bytes(raw_docx)
        return {"output": str(out), "format": "docx", "size_bytes": len(raw_docx)}
    if src_ext == ".docx" and fmt == "pdf":
        from .doc_editor import _docx_bytes_to_markdown, _render_text_to_pdf_bytes

        out.parent.mkdir(parents=True, exist_ok=True)
        md_text = _docx_bytes_to_markdown(src.read_bytes())
        pdf_bytes = _render_text_to_pdf_bytes(src.stem, md_text, "docx")
        out.write_bytes(pdf_bytes)
        with fitz.open(stream=pdf_bytes, filetype="pdf") as d:
            pages = len(d)
        return {"output": str(out), "pages": pages, "format": "pdf", "size_bytes": len(pdf_bytes)}
    if src_ext in (".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".html") and fmt == "pdf":
        return text_to_pdf(src, out)

    rows = _read_tabular(src)
    _write_tabular(rows, out, fmt)
    return {
        "output": str(out),
        "rows": len(rows),
        "columns": len(rows[0]) if rows else 0,
        "format": fmt,
        "size_bytes": out.stat().st_size,
    }


def markdown_to_html(input_path: str | Path, output_path: str | Path) -> dict[str, Any]:
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = src.read_text(encoding="utf-8")
    body = md_lib.markdown(raw, extensions=["tables", "fenced_code", "toc", "nl2br"])
    html = f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{src.stem}</title>
<style>
  body {{ max-width: 860px; margin: 40px auto; padding: 0 24px; font-family: 'Segoe UI', system-ui, sans-serif;
          line-height: 1.7; color: #1f2937; background: #ffffff; }}
  pre {{ background: #0f172a; color: #e2e8f0; padding: 16px; border-radius: 8px; overflow-x: auto; }}
  code {{ font-family: Consolas, monospace; background: #f1f5f9; padding: 2px 5px; border-radius: 4px; }}
  pre code {{ background: transparent; padding: 0; }}
  table {{ border-collapse: collapse; width: 100%; margin: 16px 0; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px 12px; text-align: left; }}
  th {{ background: #f8fafc; }}
  blockquote {{ border-left: 4px solid #6366f1; margin: 16px 0; padding: 4px 16px; color: #475569; }}
</style>
</head>
<body>{body}</body>
</html>"""
    out.write_text(html, encoding="utf-8")
    return {"output": str(out), "size_bytes": out.stat().st_size, "format": "html"}


def docx_to_text(input_path: str | Path, output_path: str | Path, *, as_markdown: bool = False) -> dict[str, Any]:
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    d = docx.Document(str(src))
    lines: list[str] = []
    for para in d.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        style = (para.style.name or "").lower() if para.style else ""
        if as_markdown and "heading 1" in style:
            lines.append(f"# {txt}")
        elif as_markdown and "heading 2" in style:
            lines.append(f"## {txt}")
        elif as_markdown and "heading 3" in style:
            lines.append(f"### {txt}")
        else:
            lines.append(txt)
    for table in d.tables:
        t_rows = [[cell.text.strip().replace("\n", " ") for cell in row.cells] for row in table.rows]
        if t_rows:
            if as_markdown:
                lines.append("| " + " | ".join(t_rows[0]) + " |")
                lines.append("| " + " | ".join(["---"] * len(t_rows[0])) + " |")
                for r in t_rows[1:]:
                    lines.append("| " + " | ".join(r) + " |")
            else:
                for r in t_rows:
                    lines.append("\t".join(r))
    text = "\n\n".join(lines)
    out.write_text(text, encoding="utf-8")
    return {"output": str(out), "char_count": len(text), "size_bytes": out.stat().st_size}


def text_to_pdf(input_path: str | Path, output_path: str | Path) -> dict[str, Any]:
    from .doc_editor import _detect_kind, _render_text_to_pdf_bytes

    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = src.read_text(encoding="utf-8-sig", errors="replace")
    pdf_bytes = _render_text_to_pdf_bytes(src.stem, raw, _detect_kind(src.name))
    out.write_bytes(pdf_bytes)
    with fitz.open(stream=pdf_bytes, filetype="pdf") as d:
        pages = len(d)
    return {"output": str(out), "pages": pages, "size_bytes": len(pdf_bytes)}
