"""Image Studio operations powered by Pillow (and optional pillow-heif)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Optional

from PIL import ExifTags, Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

try:
    import pillow_heif  # type: ignore

    pillow_heif.register_heif_opener()
except Exception:
    pass


def image_info(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    with Image.open(p) as im:
        exif_dict: dict[str, str] = {}
        try:
            raw_exif = im.getexif()
            for tag_id, val in raw_exif.items():
                name = ExifTags.TAGS.get(tag_id, str(tag_id))
                exif_dict[str(name)] = str(val)[:200]
        except Exception:
            pass
        return {
            "file": str(p),
            "format": im.format,
            "mode": im.mode,
            "width": im.width,
            "height": im.height,
            "size_bytes": p.stat().st_size,
            "exif_count": len(exif_dict),
            "exif": exif_dict,
        }


def _prepare_for_format(im: Image.Image, target_fmt: str) -> Image.Image:
    fmt = target_fmt.upper()
    if fmt in ("JPG", "JPEG", "PDF", "BMP"):
        if im.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            src = im.convert("RGBA") if im.mode == "P" else im
            bg.paste(src, mask=src.split()[-1] if src.mode in ("RGBA", "LA") else None)
            return bg
        if im.mode != "RGB":
            return im.convert("RGB")
    return im


def image_process(
    input_path: str | Path,
    output_path: str | Path,
    *,
    target_format: Optional[str] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    scale_percent: Optional[float] = None,
    quality: int = 85,
    target_kb: Optional[int] = None,
    rotate: int = 0,
    flip_horizontal: bool = False,
    flip_vertical: bool = False,
    grayscale: bool = False,
    brightness: float = 1.0,
    contrast: float = 1.0,
    sharpness: float = 1.0,
    blur: float = 0.0,
    watermark_text: Optional[str] = None,
    strip_exif: bool = False,
) -> dict[str, Any]:
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    orig_size = src.stat().st_size

    with Image.open(src) as raw_im:
        im = ImageOps.exif_transpose(raw_im)
        exif_bytes = None if strip_exif else raw_im.info.get("exif")

        # Resize
        if scale_percent and scale_percent > 0 and scale_percent != 100:
            new_w = max(1, int(im.width * (scale_percent / 100.0)))
            new_h = max(1, int(im.height * (scale_percent / 100.0)))
            im = im.resize((new_w, new_h), Image.Resampling.LANCZOS)
        elif width or height:
            if width and height:
                im = im.resize((width, height), Image.Resampling.LANCZOS)
            elif width:
                ratio = width / im.width
                im = im.resize((width, max(1, int(im.height * ratio))), Image.Resampling.LANCZOS)
            elif height:
                ratio = height / im.height
                im = im.resize((max(1, int(im.width * ratio)), height), Image.Resampling.LANCZOS)

        # Transforms
        if rotate % 360 != 0:
            im = im.rotate(-rotate, expand=True)
        if flip_horizontal:
            im = ImageOps.mirror(im)
        if flip_vertical:
            im = ImageOps.flip(im)

        # Filters & adjustments
        if grayscale:
            im = ImageOps.grayscale(im).convert("RGB")
        if brightness != 1.0:
            im = ImageEnhance.Brightness(im).enhance(brightness)
        if contrast != 1.0:
            im = ImageEnhance.Contrast(im).enhance(contrast)
        if sharpness != 1.0:
            im = ImageEnhance.Sharpness(im).enhance(sharpness)
        if blur > 0:
            im = im.filter(ImageFilter.GaussianBlur(radius=blur))

        # Watermark
        if watermark_text:
            base = im.convert("RGBA")
            overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            font_size = max(16, int(min(base.width, base.height) * 0.045))
            try:
                font = ImageFont.truetype("arial.ttf", font_size)
            except Exception:
                font = ImageFont.load_default()
            bbox = draw.textbbox((0, 0), watermark_text, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            x = max(12, base.width - tw - 20)
            y = max(12, base.height - th - 16)
            draw.rectangle([x - 8, y - 6, x + tw + 8, y + th + 6], fill=(0, 0, 0, 110))
            draw.text((x, y), watermark_text, fill=(255, 255, 255, 225), font=font)
            im = Image.alpha_composite(base, overlay)

        fmt = (target_format or out.suffix.lstrip(".") or (raw_im.format or "PNG")).upper()
        if fmt == "JPG":
            fmt = "JPEG"
        im = _prepare_for_format(im, fmt)

        save_kwargs: dict[str, Any] = {}
        if exif_bytes and not strip_exif and fmt in ("JPEG", "WEBP", "TIFF"):
            save_kwargs["exif"] = exif_bytes

        if target_kb and target_kb > 0 and fmt in ("JPEG", "WEBP"):
            target_bytes = target_kb * 1024
            best_bytes: Optional[bytes] = None
            lo, hi = 12, 95
            while lo <= hi:
                mid = (lo + hi) // 2
                buf = io.BytesIO()
                im.save(buf, format=fmt, quality=mid, optimize=True)
                data = buf.getvalue()
                if len(data) <= target_bytes:
                    best_bytes = data
                    lo = mid + 1
                else:
                    hi = mid - 1
            if best_bytes is None:
                buf = io.BytesIO()
                im.save(buf, format=fmt, quality=12, optimize=True)
                best_bytes = buf.getvalue()
            out.write_bytes(best_bytes)
        else:
            if fmt in ("JPEG", "WEBP"):
                save_kwargs["quality"] = max(1, min(100, quality))
                save_kwargs["optimize"] = True
            elif fmt == "PNG":
                save_kwargs["optimize"] = True
            elif fmt == "ICO":
                save_kwargs["sizes"] = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
            im.save(out, format=fmt, **save_kwargs)

        final_w, final_h = im.width, im.height

    new_size = out.stat().st_size
    return {
        "output": str(out),
        "format": fmt,
        "width": final_w,
        "height": final_h,
        "original_bytes": orig_size,
        "output_bytes": new_size,
        "saved_percent": round((1 - new_size / orig_size) * 100, 1) if orig_size > 0 else 0.0,
    }


def image_collage(
    inputs: list[str | Path],
    output: str | Path,
    *,
    direction: str = "vertical",
    gap: int = 8,
    bg_color: tuple[int, int, int] = (18, 22, 32),
) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValueError("Birleştirme için en az 2 görsel gereklidir.")
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    imgs = [ImageOps.exif_transpose(Image.open(p)).convert("RGB") for p in inputs]
    try:
        if direction == "horizontal":
            target_h = max(im.height for im in imgs)
            resized = [
                im.resize((max(1, int(im.width * target_h / im.height)), target_h), Image.Resampling.LANCZOS)
                for im in imgs
            ]
            total_w = sum(im.width for im in resized) + gap * (len(resized) - 1)
            canvas = Image.new("RGB", (total_w, target_h), bg_color)
            x = 0
            for im in resized:
                canvas.paste(im, (x, 0))
                x += im.width + gap
        else:
            target_w = max(im.width for im in imgs)
            resized = [
                im.resize((target_w, max(1, int(im.height * target_w / im.width))), Image.Resampling.LANCZOS)
                for im in imgs
            ]
            total_h = sum(im.height for im in resized) + gap * (len(resized) - 1)
            canvas = Image.new("RGB", (target_w, total_h), bg_color)
            y = 0
            for im in resized:
                canvas.paste(im, (0, y))
                y += im.height + gap
        canvas.save(out)
        w, h = canvas.size
    finally:
        for im in imgs:
            im.close()
    return {"output": str(out), "width": w, "height": h, "count": len(inputs), "size_bytes": out.stat().st_size}


def generate_favicon_pack(input_path: str | Path, output_dir: str | Path) -> dict[str, Any]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    with Image.open(input_path) as raw:
        im = raw.convert("RGBA")
        side = min(im.width, im.height)
        left = (im.width - side) // 2
        top = (im.height - side) // 2
        square = im.crop((left, top, left + side, top + side))

        ico_path = out_dir / "favicon.ico"
        square.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        created.append(str(ico_path))

        for size, fname in [
            (16, "favicon-16x16.png"),
            (32, "favicon-32x32.png"),
            (180, "apple-touch-icon.png"),
            (192, "android-chrome-192x192.png"),
            (512, "android-chrome-512x512.png"),
        ]:
            p = out_dir / fname
            square.resize((size, size), Image.Resampling.LANCZOS).save(p, format="PNG", optimize=True)
            created.append(str(p))

    return {"outputs": created, "count": len(created)}
