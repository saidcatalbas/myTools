"""End-to-end tests for MindVault store, FTS5/TF-IDF search, import/export, RAG, CLI, and API."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf as fitz
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from mindvault.cli import app as cli_app
from mindvault.ingest import export_vault_json, export_vault_markdown, import_browser_bookmarks_html, import_file, import_folder
from mindvault.qa import ask_vault
from mindvault.store import VaultStore
from mindvault.web import create_app


def test_mindvault_store_search_graph_versions(tmp_path: Path) -> None:
    db = tmp_path / "vault.db"
    store = VaultStore(db)

    n1 = store.create_item(
        "Proje Mimarisi",
        "Python ve FastAPI ile yerel masaüstü araçları geliştiriyoruz. İlgili not: [[Veritabanı Tasarımı]] #mimari",
        collection="Yazılım",
        tags=["python", "fastapi"],
    )
    n2 = store.create_item(
        "Veritabanı Tasarımı",
        "SQLite FTS5 tam metin arama ve Türkçe karakter normalizasyonu çok hızlı çalışır. #sqlite #mimari",
        collection="Yazılım",
        tags=["sqlite"],
    )
    assert "mimari" in n1["tags"]
    assert "Veritabanı Tasarımı" in n1["links_out"]

    # Turkish accent-forgiving search ("veritabani" finds "Veritabanı", "turkce" finds "Türkçe")
    hits = store.search("turkce veritabani")
    assert len(hits) >= 1 and hits[0]["id"] == n2["id"]

    # Backlinks
    fetched_n2 = store.get_item(n2["id"])
    assert fetched_n2 is not None
    assert any(b["id"] == n1["id"] for b in fetched_n2["backlinks"])

    # Versioning & restore
    store.update_item(n1["id"], content="Güncellenmiş içerik v2")
    after_upd = store.get_item(n1["id"])
    assert after_upd is not None and len(after_upd["versions"]) == 1
    ver_id = after_upd["versions"][0]["id"]
    restored = store.restore_version(n1["id"], ver_id)
    assert "FastAPI" in restored["content"]

    # Graph & related
    graph = store.get_graph()
    assert len(graph["nodes"]) == 2
    assert any(e["kind"] == "link" for e in graph["edges"])
    assert len(store.find_related(n1["id"])) >= 1

    # Offline Q&A (RAG)
    qa = ask_vault(store, "SQLite arama nasıl çalışıyor?", provider="offline")
    assert qa["provider_used"] == "offline-extractive"
    assert any(s["id"] == n2["id"] for s in qa["sources"])


def test_mindvault_import_and_export(tmp_path: Path) -> None:
    store = VaultStore(tmp_path / "vault2.db")

    # Create PDF + MD + Bookmarks HTML
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "not.md").write_text("# Yapılacaklar\n- Haftalık plan çıkar\n", encoding="utf-8")
    pdf_p = docs_dir / "rapor.pdf"
    d = fitz.open()
    d.new_page().insert_text((72, 72), "Yillik Butce Raporu 2026 Ozet")
    d.save(pdf_p)
    d.close()

    imp = import_folder(store, docs_dir, collection="İş")
    assert imp["imported_count"] == 2
    assert len(store.search("Butce")) == 1

    bm_html = tmp_path / "bookmarks.html"
    bm_html.write_text('<DT><A HREF="https://example.com/guide">Example Guide</A>', encoding="utf-8")
    assert import_browser_bookmarks_html(store, bm_html)["imported_bookmarks"] == 1

    # Export Markdown & JSON
    md_out = tmp_path / "export_md"
    assert export_vault_markdown(store, md_out)["exported_count"] == 3
    assert any(md_out.rglob("*.md"))

    js_out = tmp_path / "backup.json"
    assert export_vault_json(store, js_out)["exported_count"] == 3
    assert len(json.loads(js_out.read_text(encoding="utf-8"))) == 3


def test_mindvault_cli_and_web(tmp_path: Path) -> None:
    db = tmp_path / "cli_vault.db"
    runner = CliRunner()
    r1 = runner.invoke(cli_app, ["add", "İlk Not", "--body", "Merhaba arşiv!", "--tags", "test,ilk", "--db", str(db), "--json"])
    assert r1.exit_code == 0
    created = json.loads(r1.output)
    assert created["title"] == "İlk Not"

    r2 = runner.invoke(cli_app, ["search", "arsiv", "--db", str(db), "--json"])
    assert r2.exit_code == 0 and len(json.loads(r2.output)) == 1

    client = TestClient(create_app(db_path=db))
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/items").json()["count"] == 1
    assert "MindVault" in client.get("/").text
