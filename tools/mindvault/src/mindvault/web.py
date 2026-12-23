"""FastAPI backend for MindVault Personal Knowledge Archive."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

import markdown as md_lib
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from mytools_common.config import load_config, redact_config, save_config
from mytools_common.launcher import pick_folder_dialog
from mytools_common.paths import get_app_data_dir
from mytools_common.text_utils import safe_filename

from . import __version__
from .ingest import (
    clip_url,
    export_vault_json,
    export_vault_markdown,
    import_browser_bookmarks_html,
    import_file,
    import_folder,
)
from .qa import ask_vault
from .store import VaultStore
from .ui import render_mindvault_html


class ItemCreateReq(BaseModel):
    title: str
    content: str = ""
    summary: str = ""
    item_type: str = "note"
    collection: str = "Genel"
    tags: list[str] = []
    source_url: str = ""
    language: str = ""
    pinned: bool = False
    favorite: bool = False


class ItemUpdateReq(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    summary: Optional[str] = None
    item_type: Optional[str] = None
    collection: Optional[str] = None
    tags: Optional[list[str]] = None
    source_url: Optional[str] = None
    language: Optional[str] = None
    pinned: Optional[bool] = None
    favorite: Optional[bool] = None
    archived: Optional[bool] = None


class ClipReq(BaseModel):
    url: str
    collection: str = "Web Arşivi"
    tags: list[str] = []


class ImportFolderReq(BaseModel):
    folder: str
    collection: Optional[str] = None
    tags: list[str] = []
    recursive: bool = True


class AskReq(BaseModel):
    question: str
    provider: str = "auto"
    top_k: int = 5


class ExportReq(BaseModel):
    output_dir: str


def create_app(db_path: Optional[str | Path] = None) -> FastAPI:
    app = FastAPI(title="MindVault", version=__version__)
    store = VaultStore(db_path=db_path)

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(render_mindvault_html())

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "app": "MindVault", "version": __version__, "db": str(store.db_path)}

    @app.get("/api/stats")
    def api_stats() -> dict[str, Any]:
        return store.stats()

    @app.get("/api/items")
    def api_list(
        q: str = "",
        item_type: Optional[str] = None,
        collection: Optional[str] = None,
        tag: Optional[str] = None,
        favorite: Optional[bool] = None,
        archived: bool = False,
        limit: int = 100,
    ) -> dict[str, Any]:
        if q.strip():
            items = store.search(q, item_type=item_type or None, collection=collection or None, tag=tag or None, limit=limit)
        else:
            items = store.list_items(
                item_type=item_type or None,
                collection=collection or None,
                tag=tag or None,
                favorite=favorite,
                archived=archived,
                limit=limit,
            )
        return {"items": items, "count": len(items)}

    @app.post("/api/items")
    def api_create(req: ItemCreateReq) -> dict[str, Any]:
        try:
            return {"ok": True, "item": store.create_item(**req.model_dump())}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/items/{item_id}")
    def api_get(item_id: int) -> dict[str, Any]:
        item = store.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
        rendered = md_lib.markdown(item["content"] or "", extensions=["tables", "fenced_code", "nl2br"])
        related = store.find_related(item_id)
        return {"item": item, "rendered_html": rendered, "related": related}

    @app.put("/api/items/{item_id}")
    def api_update(item_id: int, req: ItemUpdateReq) -> dict[str, Any]:
        try:
            item = store.update_item(item_id, **req.model_dump())
            rendered = md_lib.markdown(item["content"] or "", extensions=["tables", "fenced_code", "nl2br"])
            return {"ok": True, "item": item, "rendered_html": rendered}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/items/{item_id}")
    def api_delete(item_id: int) -> dict[str, Any]:
        ok = store.delete_item(item_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
        return {"ok": True}

    @app.post("/api/items/{item_id}/restore/{version_id}")
    def api_restore(item_id: int, version_id: int) -> dict[str, Any]:
        try:
            return {"ok": True, "item": store.restore_version(item_id, version_id)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/clip")
    def api_clip(req: ClipReq) -> dict[str, Any]:
        try:
            item = clip_url(store, req.url, collection=req.collection, tags=req.tags)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Sayfa çekilemedi: {exc}") from exc

    @app.post("/api/import/file")
    async def api_import_file(
        files: list[UploadFile] = File(...),
        collection: str = Form(default="Belgeler"),
        tags: str = Form(default=""),
    ) -> dict[str, Any]:
        tmp = Path(tempfile.mkdtemp(prefix="mv_imp_"))
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        imported = []
        errors = []
        try:
            for up in files:
                fname = safe_filename(up.filename or "dosya.txt")
                p = tmp / fname
                p.write_bytes(await up.read())
                try:
                    if fname.lower().endswith(".html") and "bookmarks" in fname.lower():
                        res = import_browser_bookmarks_html(store, p, collection=collection or "Yer İmleri")
                        imported.append({"title": fname, "bookmarks": res["imported_bookmarks"]})
                    else:
                        item = import_file(store, p, collection=collection or "Belgeler", tags=tag_list)
                        imported.append({"id": item["id"], "title": item["title"]})
                except Exception as exc:
                    errors.append({"file": fname, "error": str(exc)})
            return {"ok": True, "imported": imported, "errors": errors}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @app.post("/api/import/folder")
    def api_import_folder(req: ImportFolderReq) -> dict[str, Any]:
        try:
            return {"ok": True, **import_folder(store, req.folder, collection=req.collection, tags=req.tags, recursive=req.recursive)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/pick-folder")
    def api_pick_folder() -> dict[str, Any]:
        return {"folder": pick_folder_dialog("İçe Aktarılacak Klasör — MindVault")}

    @app.get("/api/graph")
    def api_graph() -> dict[str, Any]:
        return store.get_graph()

    @app.post("/api/ask")
    def api_ask(req: AskReq) -> dict[str, Any]:
        try:
            return {"ok": True, **ask_vault(store, req.question, provider=req.provider, top_k=req.top_k)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/export/markdown")
    def api_export_md(req: ExportReq) -> dict[str, Any]:
        try:
            return {"ok": True, **export_vault_markdown(store, req.output_dir)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/export/json")
    def api_export_json() -> FileResponse:
        out = get_app_data_dir("mindvault") / "mindvault_backup.json"
        export_vault_json(store, out)
        return FileResponse(out, filename="mindvault_backup.json")

    @app.get("/api/config")
    def api_get_config() -> dict[str, Any]:
        return redact_config(load_config())

    @app.post("/api/config")
    def api_save_config(updates: dict[str, Any]) -> dict[str, Any]:
        clean = {k: v for k, v in updates.items() if not (k.endswith("_api_key") and not v)}
        return redact_config(save_config(clean))

    return app
