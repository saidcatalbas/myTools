"""FastAPI backend for FileCraft Desktop & Web Studio."""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from mytools_common.launcher import pick_folder_dialog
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
from .ui import render_filecraft_html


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


def create_app() -> FastAPI:
    app = FastAPI(title="FileCraft", version=__version__)
    outputs_root = get_app_data_dir("filecraft") / "outputs"
    outputs_root.mkdir(parents=True, exist_ok=True)
    registry: dict[str, Path] = {}

    def _register_output(path: Path) -> dict[str, Any]:
        token = uuid.uuid4().hex[:12]
        registry[token] = path
        return {
            "token": token,
            "name": path.name,
            "path": str(path),
            "size_bytes": path.stat().st_size if path.exists() else 0,
            "size_human": format_size(path.stat().st_size if path.exists() else 0),
            "download_url": f"/api/download/{token}",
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
            dest = workdir / f"{idx:02d}_{fname}"
            content = await up.read()
            dest.write_bytes(content)
            saved.append(dest)
        return saved

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(render_filecraft_html())

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "FileCraft",
            "version": __version__,
            "ffmpeg": bool(find_ffmpeg()),
            "recipes": RECIPES,
        }

    @app.get("/api/download/{token}")
    def download(token: str) -> FileResponse:
        p = registry.get(token)
        if not p or not p.is_file():
            raise HTTPException(status_code=404, detail="Dosya bulunamadı.")
        return FileResponse(p, filename=p.name)

    @app.post("/api/pick-folder")
    def pick_folder() -> dict[str, Any]:
        folder = pick_folder_dialog("Klasör Seçin — FileCraft")
        return {"folder": folder}

    @app.post("/api/open-folder")
    def open_output_folder(path: str = Form(default="")) -> dict[str, Any]:
        target = Path(path).parent if path and Path(path).is_file() else (Path(path) if path and Path(path).is_dir() else outputs_root)
        if os.name == "nt" and target.exists():
            os.startfile(str(target))  # type: ignore[attr-defined]
        return {"opened": str(target)}

    # --- PDF Studio ---
    @app.post("/api/pdf/run")
    async def api_pdf_run(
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
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"pdf_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_pdf_"))
        try:
            saved = await _save_uploads(files, in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            stem = safe_filename(Path(files[0].filename or "belge").stem)

            if action == "info":
                return {"ok": True, "action": action, "info": pdf_info(saved[0])}
            if action == "merge":
                out = job_dir / f"{stem}_birlesik.pdf"
                res = pdf_merge(saved, out)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "split":
                res = pdf_split(saved[0], job_dir, ranges=ranges or None, each_page=each_page)
                return {"ok": True, "result": res, **_register_many(res["outputs"], f"{stem}_bolunmus")}
            if action == "compress":
                out = job_dir / f"{stem}_sikistirilmis.pdf"
                res = pdf_compress(saved[0], out, level=level)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "to_images":
                res = pdf_to_images(saved[0], job_dir, fmt=fmt, dpi=dpi, pages=ranges or None)
                return {"ok": True, "result": res, **_register_many(res["outputs"], f"{stem}_gorseller")}
            if action == "images_to_pdf":
                out = job_dir / f"{stem}_gorseller.pdf"
                res = images_to_pdf(saved, out)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "extract_text":
                ext = "md" if as_markdown else "txt"
                out = job_dir / f"{stem}.{ext}"
                res = pdf_extract_text(saved[0], pages=ranges or None, as_markdown=as_markdown, output=out)
                return {"ok": True, "result": res, "text": res["text"], **_register_many([out])}
            if action == "modify":
                out = job_dir / f"{stem}_duzenli.pdf"
                res = pdf_modify_pages(saved[0], out, rotate_angle=rotate, rotate_pages=ranges or None, delete_pages=delete_pages or None)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "watermark":
                out = job_dir / f"{stem}_filigranli.pdf"
                res = pdf_watermark_and_numbers(saved[0], out, watermark_text=watermark or None, add_page_numbers=page_numbers)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "protect":
                out = job_dir / f"{stem}_sifreli.pdf"
                res = pdf_protect(saved[0], out, password=password)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "unlock":
                out = job_dir / f"{stem}_acik.pdf"
                res = pdf_unlock(saved[0], out, password=password)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "strip_meta":
                out = job_dir / f"{stem}_temiz.pdf"
                res = pdf_strip_metadata(saved[0], out)
                return {"ok": True, "result": res, **_register_many([out])}
            raise HTTPException(status_code=400, detail=f"Bilinmeyen PDF işlemi: {action}")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    # --- Image Studio ---
    @app.post("/api/image/run")
    async def api_image_run(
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
        brightness: float = Form(default=1.0),
        contrast: float = Form(default=1.0),
        sharpness: float = Form(default=1.0),
        watermark: str = Form(default=""),
        strip_exif: bool = Form(default=False),
        direction: str = Form(default="vertical"),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"img_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_img_"))
        try:
            saved = await _save_uploads(files, in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            if action == "info":
                return {"ok": True, "infos": [image_info(p) for p in saved]}
            if action == "collage":
                out = job_dir / f"kolaj.{target_format.lower().lstrip('.') or 'png'}"
                res = image_collage(saved, out, direction=direction)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "favicon":
                res = generate_favicon_pack(saved[0], job_dir)
                return {"ok": True, "result": res, **_register_many(res["outputs"], "favicon_paketi")}

            ext = target_format.lower().lstrip(".")
            if ext == "jpeg":
                ext = "jpg"
            outputs = []
            details = []
            for orig_up, sp in zip(files, saved):
                stem = safe_filename(Path(orig_up.filename or "gorsel").stem)
                out = job_dir / f"{stem}.{ext}"
                res = image_process(
                    sp, out,
                    target_format=target_format,
                    width=width or None,
                    height=height or None,
                    scale_percent=scale_percent or None,
                    quality=quality,
                    target_kb=target_kb or None,
                    rotate=rotate,
                    flip_horizontal=flip_horizontal,
                    flip_vertical=flip_vertical,
                    grayscale=grayscale,
                    brightness=brightness,
                    contrast=contrast,
                    sharpness=sharpness,
                    watermark_text=watermark or None,
                    strip_exif=strip_exif,
                )
                outputs.append(res["output"])
                details.append(res)
            return {"ok": True, "results": details, **_register_many(outputs, "gorseller")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    # --- OCR ---
    @app.post("/api/ocr/run")
    async def api_ocr_run(
        file: UploadFile = File(...),
        dpi: int = Form(default=200),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"ocr_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_ocr_"))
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

    # --- Media (FFmpeg) ---
    @app.post("/api/media/run")
    async def api_media_run(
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
        job_dir = outputs_root / f"media_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_med_"))
        try:
            saved = await _save_uploads([file], in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            stem = safe_filename(Path(file.filename or "medya").stem)
            ext = target_format.lower().lstrip(".")

            if action == "probe":
                return {"ok": True, "info": media_probe(saved[0])}
            if action == "video":
                out = job_dir / f"{stem}_islenmis.{ext or 'mp4'}"
                res = video_convert_compress(saved[0], out, crf=crf, max_height=max_height or None, mute=mute)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "audio":
                out = job_dir / f"{stem}.{ext or 'mp3'}"
                res = extract_or_convert_audio(saved[0], out, bitrate=bitrate, normalize=normalize)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "trim":
                src_ext = saved[0].suffix.lstrip(".") or "mp4"
                out = job_dir / f"{stem}_kirpilmis.{src_ext}"
                res = media_trim(saved[0], out, start=start or "0", end=end or None, duration=duration or None)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "gif":
                out = job_dir / f"{stem}.gif"
                res = video_to_gif(saved[0], out, fps=fps, width=gif_width, start=start or None, duration=duration or None)
                return {"ok": True, "result": res, **_register_many([out])}
            raise HTTPException(status_code=400, detail=f"Bilinmeyen medya işlemi: {action}")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    # --- Data & Documents ---
    @app.post("/api/data/convert")
    async def api_data_convert(
        file: UploadFile = File(...),
        target_format: str = Form(...),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"data_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_data_"))
        try:
            saved = await _save_uploads([file], in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            stem = safe_filename(Path(file.filename or "veri").stem)
            ext = target_format.lower().lstrip(".")
            out = job_dir / f"{stem}.{ext}"
            res = convert_data_file(saved[0], out, target_format=ext)
            return {"ok": True, "result": res, **_register_many([out])}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    # --- Archive ---
    @app.post("/api/archive/run")
    async def api_archive_run(
        action: str = Form(...),
        files: list[UploadFile] = File(...),
        fmt: str = Form(default="zip"),
        password: str = Form(default=""),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"arc_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_arc_"))
        try:
            saved = await _save_uploads(files, in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            if action == "create":
                ext = "tar.gz" if fmt == "tar.gz" else fmt.lower().lstrip(".")
                out = job_dir / f"arsiv.{ext}"
                res = archive_create(saved, out, fmt=ext)
                return {"ok": True, "result": res, **_register_many([out])}
            if action == "list":
                return {"ok": True, "result": archive_list(saved[0])}
            if action == "extract":
                res = archive_extract(saved[0], job_dir, password=password or None)
                extracted_files = [str(p) for p in job_dir.rglob("*") if p.is_file()]
                return {"ok": True, "result": res, **_register_many(extracted_files, "cikarilanlar")}
            raise HTTPException(status_code=400, detail=f"Bilinmeyen arşiv işlemi: {action}")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    # --- Folder Tools: Rename, Duplicates, Organize ---
    @app.post("/api/folder/rename")
    def api_folder_rename(req: FolderRenameReq) -> dict[str, Any]:
        try:
            return {"ok": True, "result": bulk_rename(**req.model_dump())}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/folder/duplicates")
    def api_folder_duplicates(req: FolderScanReq) -> dict[str, Any]:
        try:
            return {"ok": True, "result": find_duplicates(req.folder, recursive=req.recursive, min_size_bytes=req.min_size_bytes)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/folder/duplicates/delete")
    def api_folder_duplicates_delete(req: DeletePathsReq) -> dict[str, Any]:
        try:
            return {"ok": True, "result": delete_duplicate_files(req.paths)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/folder/organize")
    def api_folder_organize(req: OrganizeReq) -> dict[str, Any]:
        try:
            return {"ok": True, "result": organize_folder(req.folder, mode=req.mode, dry_run=req.dry_run)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # --- Security, Hash & Diff ---
    @app.post("/api/security/hash")
    async def api_security_hash(file: UploadFile = File(...), expected: str = Form(default="")) -> dict[str, Any]:
        in_dir = Path(tempfile.mkdtemp(prefix="fc_hash_"))
        try:
            saved = await _save_uploads([file], in_dir)
            return {"ok": True, "result": compute_hashes(saved[0], expected=expected or None)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/security/crypto")
    async def api_security_crypto(
        action: str = Form(...),
        file: UploadFile = File(...),
        password: str = Form(...),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"sec_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_sec_"))
        try:
            saved = await _save_uploads([file], in_dir)
            job_dir.mkdir(parents=True, exist_ok=True)
            orig_name = safe_filename(file.filename or "dosya")
            if action == "encrypt":
                out = job_dir / f"{orig_name}.fcenc"
                res = encrypt_file(saved[0], out, password)
            else:
                clean_name = orig_name[:-6] if orig_name.endswith(".fcenc") else f"cozulmus_{orig_name}"
                out = job_dir / clean_name
                res = decrypt_file(saved[0], out, password)
            return {"ok": True, "result": res, **_register_many([out])}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    @app.post("/api/security/diff")
    async def api_security_diff(file_a: UploadFile = File(...), file_b: UploadFile = File(...)) -> dict[str, Any]:
        in_dir = Path(tempfile.mkdtemp(prefix="fc_diff_"))
        try:
            saved = await _save_uploads([file_a, file_b], in_dir)
            return {"ok": True, "result": diff_text_files(saved[0], saved[1])}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    # --- Recipes ---
    @app.post("/api/recipes/run")
    async def api_recipes_run(
        recipe_id: str = Form(...),
        files: list[UploadFile] = File(...),
        watermark: str = Form(default=""),
        max_width: int = Form(default=1920),
        quality: int = Form(default=82),
    ) -> dict[str, Any]:
        job_dir = outputs_root / f"rcp_{uuid.uuid4().hex[:8]}"
        in_dir = Path(tempfile.mkdtemp(prefix="fc_rcp_"))
        try:
            saved = await _save_uploads(files, in_dir)
            res = run_recipe(recipe_id, saved, job_dir, watermark=watermark or None, max_width=max_width, quality=quality)
            outs = res.get("outputs") or ([res["output"]] if res.get("output") else [])
            return {"ok": True, "result": res, **_register_many(outs, f"recete_{recipe_id}")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            shutil.rmtree(in_dir, ignore_errors=True)

    return app
