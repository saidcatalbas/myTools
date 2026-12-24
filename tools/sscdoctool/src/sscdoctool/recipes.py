"""Multi-step smart file processing recipes (pipelines)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from .image_ops import image_process
from .pdf_ops import pdf_compress, pdf_merge, pdf_strip_metadata, pdf_watermark_and_numbers


RECIPES: dict[str, dict[str, str]] = {
    "web-images": {
        "name": "Web Görsel Optimizasyonu",
        "description": "Tüm görselleri en fazla 1920px genişliğe ölçekler, WebP (kalite 82) yapar ve EXIF/GPS bilgisini temizler.",
    },
    "pdf-delivery": {
        "name": "PDF Teslimat Paketi",
        "description": "Birden çok PDF'i birleştirir, sıkıştırır, sayfa numarası (ve isteğe bağlı filigran) ekler ve metadata temizler.",
    },
    "privacy-photos": {
        "name": "Gizlilik Dostu Fotoğraf Paketi",
        "description": "Fotoğraflardaki konum/kamera EXIF verilerini temizler ve optimize JPG olarak kaydeder.",
    },
}


def run_recipe(
    recipe_id: str,
    inputs: list[str | Path],
    output_dir: str | Path,
    *,
    watermark: Optional[str] = None,
    max_width: int = 1920,
    quality: int = 82,
) -> dict[str, Any]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not inputs:
        raise ValueError("Reçete için en az bir girdi dosyası gereklidir.")

    if recipe_id == "web-images":
        outputs = []
        total_before = 0
        total_after = 0
        for p in inputs:
            src = Path(p)
            dst = out_dir / f"{src.stem}.webp"
            res = image_process(
                src, dst, target_format="WEBP", width=max_width, quality=quality, strip_exif=True
            )
            outputs.append(res["output"])
            total_before += res["original_bytes"]
            total_after += res["output_bytes"]
        return {
            "recipe": recipe_id,
            "outputs": outputs,
            "count": len(outputs),
            "original_bytes": total_before,
            "output_bytes": total_after,
            "saved_percent": round((1 - total_after / total_before) * 100, 1) if total_before else 0.0,
        }

    if recipe_id == "privacy-photos":
        outputs = []
        for p in inputs:
            src = Path(p)
            dst = out_dir / f"{src.stem}_temiz.jpg"
            res = image_process(src, dst, target_format="JPEG", quality=88, strip_exif=True)
            outputs.append(res["output"])
        return {"recipe": recipe_id, "outputs": outputs, "count": len(outputs)}

    if recipe_id == "pdf-delivery":
        step1 = out_dir / "_tmp_merged.pdf"
        step2 = out_dir / "_tmp_compressed.pdf"
        step3 = out_dir / "_tmp_marked.pdf"
        final = out_dir / "teslimat_paketi.pdf"
        try:
            if len(inputs) > 1:
                pdf_merge(inputs, step1)
                current = step1
            else:
                current = Path(inputs[0])
            pdf_compress(current, step2, level="balanced")
            pdf_watermark_and_numbers(
                step2, step3, watermark_text=watermark or None, add_page_numbers=True
            )
            res = pdf_strip_metadata(step3, final)
            return {"recipe": recipe_id, "output": str(final), "size_bytes": res["size_bytes"]}
        finally:
            for tmp in (step1, step2, step3):
                if tmp.exists():
                    tmp.unlink(missing_ok=True)

    raise ValueError(f"Bilinmeyen reçete: {recipe_id}")
