"""FastAPI backend for BriefCast Audio/Video/Meeting Summarizer."""

from __future__ import annotations

import shutil
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

import markdown as md_lib
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from pydantic import BaseModel

from mytools_common.config import load_config, redact_config, save_config
from mytools_common.paths import find_ffmpeg, get_app_data_dir
from mytools_common.text_utils import safe_filename

from . import __version__
from .history import BriefHistory, save_brief_to_mindvault
from .summarizer import TEMPLATES, check_providers, summarize_transcript
from .transcriber import (
    AVAILABLE_WHISPER_MODELS,
    export_transcript_srt,
    export_transcript_vtt,
    ingest_youtube,
    transcribe_media,
)
from .ui import render_briefcast_html


class YoutubeJobReq(BaseModel):
    url: str
    template: str = "video"
    provider: str = "auto"
    model_size: str = "small"
    language: str = "auto"
    prefer_subtitles: bool = True
    custom_instruction: str = ""
    save_to_vault: bool = False


class ResummarizeReq(BaseModel):
    template: str = "meeting"
    provider: str = "auto"
    custom_instruction: str = ""


def create_app(db_path: Optional[str | Path] = None) -> FastAPI:
    app = FastAPI(title="BriefCast", version=__version__)
    history = BriefHistory(db_path=db_path)
    media_store = get_app_data_dir("briefcast") / "media"
    media_store.mkdir(parents=True, exist_ok=True)
    jobs: dict[str, dict[str, Any]] = {}

    def _run_job(job_id: str, fn: Any) -> None:
        def _worker() -> None:
            try:
                jobs[job_id]["status"] = "running"
                result = fn(lambda msg, pct: jobs[job_id].update({"message": msg, "progress": round(pct, 1)}))
                jobs[job_id].update({"status": "done", "progress": 100.0, "message": "Tamamlandı", "session": result})
            except Exception as exc:
                jobs[job_id].update({"status": "error", "error": str(exc), "message": f"Hata: {exc}"})

        threading.Thread(target=_worker, daemon=True).start()

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(render_briefcast_html())

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "BriefCast",
            "version": __version__,
        }

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "BriefCast",
            "version": __version__,
            "ffmpeg": bool(find_ffmpeg()),
            "models": AVAILABLE_WHISPER_MODELS,
            "templates": TEMPLATES,
            "providers": check_providers(),
        }

    @app.get("/api/jobs/{job_id}")
    def api_job_status(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="İş bulunamadı.")
        return job

    @app.post("/api/process/file")
    async def api_process_file(
        file: UploadFile = File(...),
        template: str = Form(default="meeting"),
        provider: str = Form(default="auto"),
        model_size: str = Form(default="small"),
        language: str = Form(default="auto"),
        custom_instruction: str = Form(default=""),
        save_to_vault: bool = Form(default=False),
    ) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:10]
        fname = safe_filename(file.filename or "kayit.webm")
        saved_path = media_store / f"{job_id}_{fname}"
        saved_path.write_bytes(await file.read())
        jobs[job_id] = {"id": job_id, "status": "queued", "progress": 2.0, "message": "Hazırlanıyor..."}

        def _task(cb: Any) -> dict[str, Any]:
            tr = transcribe_media(saved_path, model_size=model_size, language=language, progress_cb=cb)
            cb("Özet oluşturuluyor...", 92.0)
            sm = summarize_transcript(
                tr["text"],
                segments=tr["segments"],
                template=template,
                provider=provider,
                title=Path(fname).stem,
                custom_instruction=custom_instruction,
            )
            merged = {**tr, **sm, "title": Path(fname).stem, "media_path": str(saved_path)}
            saved = history.save_session(merged)
            if save_to_vault:
                saved["vault_sync"] = save_brief_to_mindvault(saved)
            return saved

        _run_job(job_id, _task)
        return {"ok": True, "job_id": job_id}

    @app.post("/api/process/youtube")
    def api_process_youtube(req: YoutubeJobReq) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:10]
        jobs[job_id] = {"id": job_id, "status": "queued", "progress": 2.0, "message": "YouTube bağlantısı işleniyor..."}

        def _task(cb: Any) -> dict[str, Any]:
            tr = ingest_youtube(
                req.url,
                prefer_subtitles=req.prefer_subtitles,
                model_size=req.model_size,
                language=req.language,
                progress_cb=cb,
            )
            cb("Özet oluşturuluyor...", 92.0)
            sm = summarize_transcript(
                tr["text"],
                segments=tr["segments"],
                template=req.template,
                provider=req.provider,
                title=tr.get("title", "Video"),
                custom_instruction=req.custom_instruction,
            )
            merged = {**tr, **sm}
            saved = history.save_session(merged)
            if req.save_to_vault:
                saved["vault_sync"] = save_brief_to_mindvault(saved)
            return saved

        _run_job(job_id, _task)
        return {"ok": True, "job_id": job_id}

    @app.get("/api/sessions")
    def api_sessions() -> dict[str, Any]:
        return {"sessions": history.list_sessions()}

    @app.get("/api/sessions/{session_id}")
    def api_session_get(session_id: int) -> dict[str, Any]:
        s = history.get_session(session_id)
        if not s:
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
        s["summary_html"] = md_lib.markdown(s["summary_markdown"] or "", extensions=["tables", "fenced_code", "nl2br"])
        s["has_media"] = bool(s.get("media_path") and Path(s["media_path"]).is_file())
        return {"session": s}

    @app.get("/api/sessions/{session_id}/media")
    def api_session_media(session_id: int) -> FileResponse:
        s = history.get_session(session_id)
        if not s or not s.get("media_path") or not Path(s["media_path"]).is_file():
            raise HTTPException(status_code=404, detail="Medya dosyası bulunamadı.")
        return FileResponse(s["media_path"])

    @app.post("/api/sessions/{session_id}/resummarize")
    def api_resummarize(session_id: int, req: ResummarizeReq) -> dict[str, Any]:
        s = history.get_session(session_id)
        if not s:
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
        sm = summarize_transcript(
            s["transcript_text"],
            segments=s["segments"],
            template=req.template,
            provider=req.provider,
            title=s["title"],
            custom_instruction=req.custom_instruction,
        )
        new_sess = history.save_session({**s, **sm, "text": s["transcript_text"]})
        new_sess["summary_html"] = md_lib.markdown(new_sess["summary_markdown"] or "", extensions=["tables", "fenced_code", "nl2br"])
        return {"ok": True, "session": new_sess}

    @app.post("/api/sessions/{session_id}/send-to-vault")
    def api_send_vault(session_id: int) -> dict[str, Any]:
        s = history.get_session(session_id)
        if not s:
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
        return {"ok": True, **save_brief_to_mindvault(s)}

    @app.delete("/api/sessions/{session_id}")
    def api_delete_session(session_id: int) -> dict[str, Any]:
        s = history.get_session(session_id)
        if s and s.get("media_path"):
            Path(s["media_path"]).unlink(missing_ok=True)
        history.delete_session(session_id)
        return {"ok": True}

    @app.get("/api/sessions/{session_id}/export/{fmt}")
    def api_export_session(session_id: int, fmt: str) -> PlainTextResponse:
        s = history.get_session(session_id)
        if not s:
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
        fname = safe_filename(s["title"])
        fmt = fmt.lower()
        if fmt == "srt":
            body = export_transcript_srt(s["segments"])
            return PlainTextResponse(body, headers={"Content-Disposition": f'attachment; filename="{fname}.srt"'})
        if fmt == "vtt":
            body = export_transcript_vtt(s["segments"])
            return PlainTextResponse(body, headers={"Content-Disposition": f'attachment; filename="{fname}.vtt"'})
        if fmt == "txt":
            return PlainTextResponse(s["transcript_text"], headers={"Content-Disposition": f'attachment; filename="{fname}.txt"'})
        # default markdown
        md = f"{s['summary_markdown']}\n\n---\n\n## Transkript\n\n{s['transcript_text']}\n"
        return PlainTextResponse(md, headers={"Content-Disposition": f'attachment; filename="{fname}.md"'})

    @app.get("/api/config")
    def api_get_cfg() -> dict[str, Any]:
        return {"config": redact_config(load_config()), "providers": check_providers()}

    @app.post("/api/config")
    def api_save_cfg(updates: dict[str, Any]) -> dict[str, Any]:
        clean = {k: v for k, v in updates.items() if not (k.endswith("_api_key") and not v)}
        saved = save_config(clean)
        return {"config": redact_config(saved), "providers": check_providers()}

    return app
