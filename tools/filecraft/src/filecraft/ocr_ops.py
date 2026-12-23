"""Offline OCR for images and scanned PDFs powered by RapidOCR (ONNX)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz
import numpy as np
from PIL import Image

_OCR_ENGINE: Any = None
_OCR_LOCK = threading.Lock()


def _get_engine() -> Any:
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        with _OCR_LOCK:
            if _OCR_ENGINE is None:
                from rapidocr_onnxruntime import RapidOCR

                _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def ocr_image_array(img_array: np.ndarray) -> tuple[str, list[dict[str, Any]]]:
    engine = _get_engine()
    result, _ = engine(img_array)
    if not result:
        return "", []
    lines: list[str] = []
    blocks: list[dict[str, Any]] = []
    for item in result:
        box, text, score = item[0], str(item[1]), float(item[2])
        lines.append(text)
        blocks.append({"text": text, "confidence": round(score, 3), "box": box})
    return "\n".join(lines), blocks


def run_ocr(
    input_path: str | Path,
    *,
    output: Optional[str | Path] = None,
    dpi: int = 200,
    max_pages: Optional[int] = None,
) -> dict[str, Any]:
    """Run offline OCR on an image file or multi-page PDF."""
    src = Path(input_path)
    ext = src.suffix.lower()
    page_results: list[dict[str, Any]] = []

    if ext == ".pdf":
        with fitz.open(src) as doc:
            total = len(doc)
            limit = min(total, max_pages) if max_pages else total
            mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
            for idx in range(limit):
                pix = doc[idx].get_pixmap(matrix=mat, alpha=False)
                arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
                text, blocks = ocr_image_array(arr)
                page_results.append({
                    "page": idx + 1,
                    "text": text,
                    "line_count": len(blocks),
                    "avg_confidence": round(sum(b["confidence"] for b in blocks) / len(blocks), 3) if blocks else 0.0,
                })
        full_text = "\n\n".join(
            f"--- Sayfa {r['page']} ---\n{r['text']}" for r in page_results if r["text"]
        ).strip()
    else:
        with Image.open(src) as im:
            rgb = im.convert("RGB")
            arr = np.array(rgb)
        text, blocks = ocr_image_array(arr)
        page_results.append({
            "page": 1,
            "text": text,
            "line_count": len(blocks),
            "avg_confidence": round(sum(b["confidence"] for b in blocks) / len(blocks), 3) if blocks else 0.0,
        })
        full_text = text

    out_str = None
    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(full_text, encoding="utf-8")
        out_str = str(out_path)

    return {
        "file": str(src),
        "text": full_text,
        "char_count": len(full_text),
        "pages": page_results,
        "output": out_str,
    }
