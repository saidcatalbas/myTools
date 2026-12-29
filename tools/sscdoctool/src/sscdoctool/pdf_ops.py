"""PDF Studio operations powered by PyMuPDF (fitz) and Pillow."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz  # PyMuPDF
from PIL import Image


_NAT_CHUNK_RE = re.compile(r"(\d+)")


def natural_sort_key(item: str | Path) -> list[tuple[int, int | str]]:
    """Human-friendly alphanumeric sort key (e.g. sayfa_2.pdf before sayfa_10.pdf)."""
    name = Path(item).name.casefold()
    key: list[tuple[int, int | str]] = []
    for chunk in _NAT_CHUNK_RE.split(name):
        if not chunk:
            continue
        if chunk.isdigit():
            key.append((0, int(chunk)))
        else:
            key.append((1, chunk))
    return key


def parse_page_ranges(spec: str, total_pages: int) -> list[int]:
    """Parse 1-indexed page spec like '1-3, 5, 8-end' into sorted 0-indexed list."""
    if not spec or spec.strip().lower() in ("all", "hepsi", "*"):
        return list(range(total_pages))
    pages: list[int] = []
    seen: set[int] = set()
    for part in spec.replace(";", ",").split(","):
        token = part.strip().lower()
        if not token:
            continue
        if "-" in token:
            a_str, b_str = token.split("-", 1)
            start = 1 if not a_str.strip() else int(a_str.strip())
            end = total_pages if b_str.strip() in ("", "end", "son") else int(b_str.strip())
            step = 1 if start <= end else -1
            for p in range(start, end + step, step):
                idx = p - 1
                if 0 <= idx < total_pages and idx not in seen:
                    seen.add(idx)
                    pages.append(idx)
        else:
            p = total_pages if token in ("end", "son") else int(token)
            idx = p - 1
            if 0 <= idx < total_pages and idx not in seen:
                seen.add(idx)
                pages.append(idx)
    if not pages:
        raise ValueError(f"Geçersiz sayfa aralığı: '{spec}' (toplam {total_pages} sayfa)")
    return pages


def pdf_info(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    with fitz.open(p) as doc:
        meta = dict(doc.metadata or {})
        sizes = []
        if not doc.needs_pass:
            for i in range(min(5, len(doc))):
                r = doc[i].rect
                sizes.append({"page": i + 1, "width_pt": round(r.width, 1), "height_pt": round(r.height, 1)})
        return {
            "file": str(p),
            "size_bytes": p.stat().st_size,
            "pages": 0 if doc.needs_pass else len(doc),
            "encrypted": bool(doc.is_encrypted),
            "needs_pass": bool(doc.needs_pass),
            "metadata": meta,
            "sample_page_sizes": sizes,
        }


def pdf_merge(inputs: list[str | Path], output: str | Path, *, sort_by_name: bool = False) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValueError("Birleştirme için en az 2 PDF dosyası gereklidir.")
    ordered = sorted(inputs, key=natural_sort_key) if sort_by_name else list(inputs)
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    merged = fitz.open()
    total_pages = 0
    try:
        for item in ordered:
            with fitz.open(item) as src:
                merged.insert_pdf(src)
                total_pages += len(src)
        merged.save(out_path, garbage=4, deflate=True)
    finally:
        merged.close()
    return {
        "output": str(out_path),
        "input_count": len(ordered),
        "order": [Path(p).name for p in ordered],
        "total_pages": total_pages,
        "size_bytes": out_path.stat().st_size,
    }


def pdf_split(
    input_path: str | Path,
    output_dir: str | Path,
    ranges: Optional[str] = None,
    each_page: bool = False,
) -> dict[str, Any]:
    src_path = Path(input_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    with fitz.open(src_path) as src:
        total = len(src)
        if each_page or not ranges:
            for idx in range(total):
                out_file = out_dir / f"{src_path.stem}_sayfa_{idx + 1:03d}.pdf"
                part = fitz.open()
                part.insert_pdf(src, from_page=idx, to_page=idx)
                part.save(out_file, garbage=3, deflate=True)
                part.close()
                created.append(str(out_file))
        else:
            selected = parse_page_ranges(ranges, total)
            out_file = out_dir / f"{src_path.stem}_secili.pdf"
            part = fitz.open()
            for idx in selected:
                part.insert_pdf(src, from_page=idx, to_page=idx)
            part.save(out_file, garbage=3, deflate=True)
            part.close()
            created.append(str(out_file))

    return {"outputs": created, "count": len(created)}


def pdf_modify_pages(
    input_path: str | Path,
    output: str | Path,
    *,
    rotate_angle: int = 0,
    rotate_pages: Optional[str] = None,
    delete_pages: Optional[str] = None,
) -> dict[str, Any]:
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(input_path) as doc:
        total = len(doc)
        if rotate_angle and rotate_angle % 90 == 0:
            r_indices = parse_page_ranges(rotate_pages or "all", total)
            for idx in r_indices:
                page = doc[idx]
                page.set_rotation((page.rotation + rotate_angle) % 360)
        if delete_pages:
            del_set = set(parse_page_ranges(delete_pages, total))
            for idx in sorted(del_set, reverse=True):
                doc.delete_page(idx)
        doc.save(out_path, garbage=4, deflate=True)
        final_pages = len(doc)
    return {"output": str(out_path), "pages": final_pages, "size_bytes": out_path.stat().st_size}


def pdf_compress(
    input_path: str | Path,
    output: str | Path,
    level: str = "balanced",
) -> dict[str, Any]:
    """Compress PDF by optimizing streams and optionally re-encoding embedded images."""
    src_path = Path(input_path)
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    orig_size = src_path.stat().st_size

    presets = {
        "low": {"dpi_limit": 200, "quality": 85},
        "balanced": {"dpi_limit": 150, "quality": 70},
        "max": {"dpi_limit": 110, "quality": 50},
    }
    cfg = presets.get(level.lower(), presets["balanced"])

    with fitz.open(src_path) as doc:
        seen_xrefs: set[int] = set()
        for page in doc:
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    base = doc.extract_image(xref)
                    img_bytes = base.get("image")
                    if not img_bytes or len(img_bytes) < 12_000:
                        continue
                    im = Image.open(io.BytesIO(img_bytes))
                    if im.mode in ("RGBA", "LA", "P"):
                        im = im.convert("RGB")
                    elif im.mode != "RGB":
                        im = im.convert("RGB")

                    max_dim = cfg["dpi_limit"] * 10
                    if max(im.size) > max_dim:
                        im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

                    buf = io.BytesIO()
                    im.save(buf, format="JPEG", quality=cfg["quality"], optimize=True)
                    new_bytes = buf.getvalue()
                    if len(new_bytes) < len(img_bytes) * 0.92:
                        page.replace_image(xref, stream=new_bytes)
                except Exception:
                    continue

        doc.save(out_path, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)

    new_size = out_path.stat().st_size
    saved_pct = round((1 - (new_size / orig_size)) * 100, 1) if orig_size > 0 else 0.0
    return {
        "output": str(out_path),
        "original_bytes": orig_size,
        "compressed_bytes": new_size,
        "saved_percent": saved_pct,
    }


def pdf_to_images(
    input_path: str | Path,
    output_dir: str | Path,
    *,
    fmt: str = "png",
    dpi: int = 150,
    pages: Optional[str] = None,
) -> dict[str, Any]:
    src_path = Path(input_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = fmt.lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    created: list[str] = []

    with fitz.open(src_path) as doc:
        indices = parse_page_ranges(pages or "all", len(doc))
        zoom = max(0.5, dpi / 72.0)
        mat = fitz.Matrix(zoom, zoom)
        for idx in indices:
            pix = doc[idx].get_pixmap(matrix=mat, alpha=False)
            out_file = out_dir / f"{src_path.stem}_p{idx + 1:03d}.{ext}"
            if ext in ("jpg", "webp"):
                im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                im.save(out_file, quality=90)
            else:
                pix.save(str(out_file))
            created.append(str(out_file))

    return {"outputs": created, "count": len(created), "format": ext, "dpi": dpi}


def images_to_pdf(image_paths: list[str | Path], output: str | Path, *, sort_by_name: bool = False) -> dict[str, Any]:
    if not image_paths:
        raise ValueError("En az bir görsel seçilmelidir.")
    ordered = sorted(image_paths, key=natural_sort_key) if sort_by_name else list(image_paths)
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_images: list[Image.Image] = []
    try:
        for p in ordered:
            im = Image.open(p)
            if im.mode in ("RGBA", "LA", "P"):
                bg = Image.new("RGB", im.size, (255, 255, 255))
                if im.mode == "P":
                    im = im.convert("RGBA")
                bg.paste(im, mask=im.split()[-1] if im.mode in ("RGBA", "LA") else None)
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            pil_images.append(im)
        pil_images[0].save(out_path, "PDF", resolution=150.0, save_all=True, append_images=pil_images[1:])
    finally:
        for im in pil_images:
            im.close()
    return {
        "output": str(out_path),
        "pages": len(ordered),
        "order": [Path(p).name for p in ordered],
        "size_bytes": out_path.stat().st_size,
    }


def pdf_extract_text(
    input_path: str | Path,
    *,
    pages: Optional[str] = None,
    as_markdown: bool = False,
    output: Optional[str | Path] = None,
) -> dict[str, Any]:
    src_path = Path(input_path)
    chunks: list[str] = []
    with fitz.open(src_path) as doc:
        indices = parse_page_ranges(pages or "all", len(doc))
        for idx in indices:
            text = doc[idx].get_text("text").strip()
            if as_markdown:
                chunks.append(f"## Sayfa {idx + 1}\n\n{text}")
            else:
                chunks.append(f"--- Sayfa {idx + 1} ---\n{text}")
    full_text = "\n\n".join(chunks).strip()
    out_str = None
    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(full_text, encoding="utf-8")
        out_str = str(out_path)
    return {
        "text": full_text,
        "char_count": len(full_text),
        "pages_extracted": len(chunks),
        "output": out_str,
    }


def pdf_watermark_and_numbers(
    input_path: str | Path,
    output: str | Path,
    *,
    watermark_text: Optional[str] = None,
    opacity: float = 0.22,
    add_page_numbers: bool = False,
    number_format: str = "{page} / {total}",
) -> dict[str, Any]:
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(input_path) as doc:
        total = len(doc)
        for idx, page in enumerate(doc):
            rect = page.rect
            if watermark_text:
                fontsize = max(24, min(rect.width, rect.height) * 0.08)
                center = fitz.Point(rect.width / 2, rect.height / 2)
                tw = fitz.get_text_length(watermark_text, fontname="helv", fontsize=fontsize)
                origin = fitz.Point(center.x - tw / 2, center.y)
                morph = (center, fitz.Matrix(-40))
                page.insert_text(
                    origin,
                    watermark_text,
                    fontsize=fontsize,
                    fontname="helv",
                    color=(0.45, 0.45, 0.45),
                    fill_opacity=max(0.05, min(1.0, opacity)),
                    morph=morph,
                )
            if add_page_numbers:
                label = number_format.format(page=idx + 1, total=total)
                tw = fitz.get_text_length(label, fontname="helv", fontsize=10)
                page.insert_text(
                    fitz.Point((rect.width - tw) / 2, rect.height - 20),
                    label,
                    fontsize=10,
                    fontname="helv",
                    color=(0.35, 0.35, 0.35),
                )
        doc.save(out_path, garbage=4, deflate=True)
    return {"output": str(out_path), "pages": total, "size_bytes": out_path.stat().st_size}


def pdf_protect(
    input_path: str | Path,
    output: str | Path,
    password: str,
    owner_password: Optional[str] = None,
) -> dict[str, Any]:
    if not password:
        raise ValueError("Parola boş olamaz.")
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(input_path) as doc:
        doc.save(
            out_path,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=password,
            owner_pw=owner_password or password,
            permissions=fitz.PDF_PERM_PRINT | fitz.PDF_PERM_ACCESSIBILITY,
        )
    return {"output": str(out_path), "encrypted": True, "size_bytes": out_path.stat().st_size}


def pdf_unlock(input_path: str | Path, output: str | Path, password: str) -> dict[str, Any]:
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(input_path) as doc:
        if doc.needs_pass and not doc.authenticate(password):
            raise ValueError("PDF parolası hatalı.")
        doc.save(out_path, encryption=fitz.PDF_ENCRYPT_NONE, garbage=3, deflate=True)
    return {"output": str(out_path), "encrypted": False, "size_bytes": out_path.stat().st_size}


def pdf_strip_metadata(input_path: str | Path, output: str | Path) -> dict[str, Any]:
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(input_path) as doc:
        doc.set_metadata({})
        try:
            doc.del_xml_metadata()
        except Exception:
            pass
        doc.save(out_path, garbage=4, deflate=True)
    return {"output": str(out_path), "metadata_cleared": True, "size_bytes": out_path.stat().st_size}
