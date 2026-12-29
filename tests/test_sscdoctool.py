"""Comprehensive functional, security, multi-format editor, workbench, and CLI tests for sscDocTool."""

from __future__ import annotations

import base64
import io
import json
import subprocess
from pathlib import Path

import docx
import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from typer.testing import CliRunner

from mytools_common.paths import find_ffmpeg
from sscdoctool.archive_ops import (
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
from sscdoctool.cli import app as cli_app
from sscdoctool.data_ops import convert_data_file
from sscdoctool.doc_editor import TextDocumentManager
from sscdoctool.engine import SscDocEngine
from sscdoctool.image_ops import generate_favicon_pack, image_collage, image_info, image_process
from sscdoctool.media_ops import extract_or_convert_audio, media_probe, media_trim, video_convert_compress, video_to_gif
from sscdoctool.ocr_ops import run_ocr
from sscdoctool.pdf_ops import (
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
from sscdoctool.recipes import run_recipe
from sscdoctool.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME, audit_pdf_security, sanitize_pdf_document
from sscdoctool.web import create_app


def _create_sample_pdf(path: Path, text: str = "Merhaba Dünya! GIZLI_TC_98765432100", pages: int = 2) -> Path:
    doc = fitz.open()
    for i in range(pages):
        p = doc.new_page(width=595, height=842)
        p.insert_text((72, 100), f"Sayfa {i + 1}: {text}", fontsize=14)
    doc.set_metadata({"author": "SecretAuthor", "title": "TestPDF", "creator": "TestApp"})
    doc.save(path)
    doc.close()
    return path


def _create_malicious_style_pdf(path: Path) -> Path:
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Malicious action test document")
    p.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(72, 60, 220, 85), "uri": "https://evil.example.test"})
    doc.set_metadata({"author": "LeakUser", "creator": "LeakyTool"})
    doc.embfile_add("payload.txt", b"hidden attachment data", filename="payload.txt")
    js_xref = doc.get_new_xref()
    doc.update_object(js_xref, "<< /S /JavaScript /JS (app.alert('xss')) >>")
    doc.xref_set_key(doc.pdf_catalog(), "OpenAction", f"{js_xref} 0 R")
    doc.save(path)
    doc.close()
    return path


def _create_form_pdf(path: Path) -> Path:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    w = fitz.Widget()
    w.field_name = "ad_soyad"
    w.field_label = "Ad Soyad"
    w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    w.rect = fitz.Rect(72, 100, 300, 128)
    w.field_value = ""
    page.add_widget(w)
    doc.save(path)
    doc.close()
    return path


def _create_sample_docx(path: Path) -> Path:
    d = docx.Document()
    d.add_heading("Proje Özeti", level=1)
    d.add_paragraph("Merhaba benim adım Said. Türkçe karakterler: ğüşıöçĞÜŞİÖÇ.")
    tbl = d.add_table(rows=2, cols=2)
    tbl.rows[0].cells[0].text = "Alan"
    tbl.rows[0].cells[1].text = "Değer"
    tbl.rows[1].cells[0].text = "Uygulama"
    tbl.rows[1].cells[1].text = "sscDocTool"
    d.save(path)
    return path


def _make_sample_image(path: Path, size: tuple[int, int] = (320, 200), color: tuple[int, int, int] = (40, 120, 220)) -> Path:
    im = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(im)
    draw.rectangle([20, 20, size[0] - 20, size[1] - 20], outline=(255, 255, 255), width=4)
    im.save(path)
    return path


# ---------------------------------------------------------------------------
# 1. PDF Security Auditor, Sanitizer & Direct Editor Tests
# ---------------------------------------------------------------------------
def test_pdf_security_audit_and_sanitize(tmp_path: Path) -> None:
    mal = _create_malicious_style_pdf(tmp_path / "malicious.pdf")
    audit = audit_pdf_security(mal)
    assert audit["risk_level"] == "high"
    assert audit["javascript_objects"] >= 1
    assert "payload.txt" in audit["embedded_files"]
    assert len(audit["external_links"]) >= 1
    assert audit["metadata_fields"].get("author") == "LeakUser"

    with fitz.open(mal) as doc:
        res = sanitize_pdf_document(doc, strip_links=True)
        assert res["sanitized"] is True
        assert res["removed_attachments"] == 1
        clean_path = tmp_path / "sanitized.pdf"
        doc.save(clean_path, garbage=4, deflate=True, clean=True)

    post = audit_pdf_security(clean_path)
    assert post["risk_level"] == "clean"
    assert post["javascript_objects"] == 0
    assert post["embedded_files"] == []
    assert post["external_links"] == []
    assert post["metadata_fields"] == {}


def test_true_permanent_redaction_and_turkish_editing(tmp_path: Path) -> None:
    pdf_path = _create_sample_pdf(tmp_path / "secret.pdf", text="GIZLI_TC_98765432100", pages=2)
    eng = SscDocEngine()
    try:
        info = eng.open_path(pdf_path)
        doc_id = info["doc_id"]

        hits = eng.search_text(doc_id, "GIZLI_TC_98765432100")
        assert hits["total_matches"] == 2
        m = hits["matches"][0]
        eng.apply_true_redaction(
            doc_id, 1,
            x0_pct=m["x0_pct"], y0_pct=m["y0_pct"], x1_pct=m["x1_pct"], y1_pct=m["y1_pct"],
            fill_color="#000000",
        )
        p1_txt = eng.get_page_text(doc_id, page_num=1)["text"]
        assert "GIZLI_TC_98765432100" not in p1_txt

        eng.add_text(doc_id, 1, x_pct=0.1, y_pct=0.3, text="Şemsi Paşa ğüşıöçĞÜŞİÖÇ", font_size=14, bold=True)
        p1_after = eng.get_page_text(doc_id, page_num=1)["text"]
        assert "Şemsi" in p1_after and "ğüşıöç" in p1_after

        eng.add_highlight(doc_id, 1, x0_pct=0.1, y0_pct=0.28, x1_pct=0.5, y1_pct=0.35)
        eng.add_shape(doc_id, 1, shape="arrow", x0_pct=0.1, y0_pct=0.4, x1_pct=0.4, y1_pct=0.5)
        eng.add_ink_drawing(doc_id, 1, strokes=[[[0.1, 0.6], [0.2, 0.65], [0.3, 0.6]]])
        eng.add_sticky_note(doc_id, 1, x_pct=0.6, y_pct=0.2, note_text="Kontrol edildi")

        sess = eng.get(doc_id)
        assert sess.undo() is True
        assert sess.redo() is True

        assert eng.duplicate_page(doc_id, 1)["page_count"] == 3
        eng.rotate_page(doc_id, 1, delta=90)
        assert eng.insert_blank_page(doc_id, after_page=2)["page_count"] == 4
        assert eng.reorder_pages(doc_id, [4, 3, 2, 1])["page_count"] == 4
        assert eng.delete_page(doc_id, 4)["page_count"] == 3
        extracted = eng.extract_pages_bytes(doc_id, [1, 2])
        with fitz.open(stream=extracted, filetype="pdf") as ex_doc:
            assert len(ex_doc) == 2

        eng.add_watermark_and_numbers(doc_id, watermark="GİZLİ", page_numbers=True)
        eng.compress_in_place(doc_id, level="balanced")

        enc_out = tmp_path / "final_encrypted.pdf"
        saved = eng.save_to_disk(doc_id, target_path=enc_out, password="StrongPassword!2026")
        assert saved["saved"] is True and enc_out.is_file()

        locked_info = eng.open_path(enc_out)
        assert locked_info["locked"] is True
        unlocked = eng.unlock_session(locked_info["doc_id"], "StrongPassword!2026")
        assert unlocked["locked"] is False and unlocked["page_count"] == 3
    finally:
        eng.cleanup()


def test_direct_text_edit_preserves_background_graphics(tmp_path: Path) -> None:
    """Verify editing 'Merhaba benim adım Said.' -> 'Merhaba Said ben!' keeps colored background intact."""
    pdf_path = tmp_path / "banner.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.draw_rect(fitz.Rect(50, 70, 500, 130), color=(0.2, 0.3, 0.6), fill=(0.9, 0.94, 1.0))
    page.insert_font(fontname="tr", fontfile=r"C:\Windows\Fonts\segoeui.ttf")
    page.insert_text(fitz.Point(72, 105), "Merhaba benim adım Said.", fontsize=15, fontname="tr", color=(0.1, 0.15, 0.4))
    doc.save(pdf_path)
    doc.close()

    eng = SscDocEngine()
    try:
        info = eng.open_path(pdf_path)
        doc_id = info["doc_id"]
        lines = eng.get_page_text_lines(doc_id, 1)
        assert len(lines) == 1 and lines[0]["text"] == "Merhaba benim adım Said."

        ln = lines[0]
        eng.edit_text_region(
            doc_id, 1,
            x0_pct=ln["x0_pct"], y0_pct=ln["y0_pct"], x1_pct=ln["x1_pct"], y1_pct=ln["y1_pct"],
            origin_x_pct=ln["origin_x_pct"], origin_y_pct=ln["origin_y_pct"],
            new_text="Merhaba Said ben!",
            font_size=ln["font_size"], color=ln["color"], bold=ln["bold"], italic=ln["italic"],
        )
        out_path = tmp_path / "banner_edited.pdf"
        eng.save_to_disk(doc_id, target_path=out_path)

        with fitz.open(out_path) as check:
            txt = check[0].get_text("text").strip()
            assert txt == "Merhaba Said ben!"
            assert "Merhaba benim adım Said." not in txt
            assert len(check[0].get_drawings()) >= 1
    finally:
        eng.cleanup()


def test_forms_and_signatures(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MYTOOLS_DATA_DIR", str(tmp_path / "appdata"))
    form_pdf = _create_form_pdf(tmp_path / "form.pdf")
    eng = SscDocEngine()
    try:
        info = eng.open_path(form_pdf)
        doc_id = info["doc_id"]
        assert info["has_forms"] is True and info["forms_count"] == 1
        assert eng.list_form_fields(doc_id)[0]["name"] == "ad_soyad"
        assert eng.fill_form_fields(doc_id, {"ad_soyad": "Said Çatalbaş"}, flatten=True)["updated_fields"] == 1

        buf = io.BytesIO()
        Image.new("RGBA", (120, 40), (0, 0, 180, 200)).save(buf, format="PNG")
        data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        sig = eng.save_signature("test_sig", data_url)
        assert sig["id"] == "test_sig"
        eng.add_image_or_signature(doc_id, 1, image_bytes=buf.getvalue(), x0_pct=0.5, y0_pct=0.7, x1_pct=0.8, y1_pct=0.8)
        assert eng.delete_signature("test_sig") is True
    finally:
        eng.cleanup()


# ---------------------------------------------------------------------------
# 2. Multi-Format Document Editor Tests (DOCX, MD, JSON, CSV, XLSX -> PDF)
# ---------------------------------------------------------------------------
def test_text_document_manager_docx_md_json_pdf_roundtrip(tmp_path: Path) -> None:
    mgr = TextDocumentManager()
    src_docx = _create_sample_docx(tmp_path / "rapor.docx")

    opened = mgr.open_path(src_docx)
    tdoc_id = opened["doc_id"]
    assert opened["kind"] == "docx"
    assert "# Proje Özeti" in opened["content"]
    assert "sscDocTool" in opened["content"]

    updated_md = opened["content"].replace("Merhaba benim adım Said.", "Merhaba Said ben!")
    mgr.update_content(tdoc_id, updated_md)

    saved_docx = tmp_path / "rapor_guncel.docx"
    save_res = mgr.save_to_disk(tdoc_id, target_path=saved_docx)
    assert save_res["saved"] is True and saved_docx.is_file()

    # Re-open saved docx and confirm text & table survived cleanly
    reopened = mgr.open_path(saved_docx)
    assert "Merhaba Said ben!" in reopened["content"]
    assert "sscDocTool" in reopened["content"]

    # Export to Turkish Unicode PDF
    pdf_bytes, pdf_name, mime = mgr.export_as_bytes(tdoc_id, "pdf")
    assert pdf_name == "rapor_guncel.pdf" and mime == "application/pdf"
    with fitz.open(stream=pdf_bytes, filetype="pdf") as d:
        txt = d[0].get_text()
        assert "Proje Özeti" in txt and "ğüşıöç" in txt

    # HTML preview strips <script> tags
    html_doc = mgr.create_new("sayfa.html", kind="html", content="<h1>Başlık</h1><script>alert(1)</script><p>Temiz</p>")
    preview = mgr.render_preview_html(html_doc["doc_id"])
    assert "<script>" not in preview and "Temiz" in preview

    # JSON pretty formatter
    jdoc = mgr.create_new("ayar.json", kind="json", content='{"ad":"Said","arac":"sscDocTool"}')
    formatted = mgr.format_content(jdoc["doc_id"])
    assert '\n  "ad": "Said"' in formatted["content"]


# ---------------------------------------------------------------------------
# 3. Unified Hardened Web Server, Multi-Format API, Workbench API & Lifecycle
# ---------------------------------------------------------------------------
def test_unified_web_security_studio_tdocs_and_workbench(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MYTOOLS_DATA_DIR", str(tmp_path / "appdata"))
    pdf_path = _create_sample_pdf(tmp_path / "web_test.pdf")
    web_app, auth, engine = create_app(initial_file=pdf_path)

    # Simulate launcher's lifecycle routes to verify middleware auth behavior on ping/closing
    @web_app.post("/api/lifecycle/ping")
    def _mock_ping():
        return {"ok": True}

    @web_app.post("/api/lifecycle/closing")
    def _mock_closing():
        return {"ok": True}

    try:
        client = TestClient(web_app)

        # 1. Public health + strict security headers
        h = client.get("/api/health")
        assert h.status_code == 200 and h.json()["app"] == "sscDocTool"
        assert "script-src 'self'" in h.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in h.headers["content-security-policy"]
        assert h.headers["x-frame-options"] == "DENY"
        assert h.headers["x-content-type-options"] == "nosniff"
        assert h.headers["referrer-policy"] == "no-referrer"

        # 2. Unauthenticated requests MUST be blocked (403) across Studio, Text Docs, Workbench, and Lifecycle
        assert client.get("/").status_code == 403
        assert client.get("/api/session/info").status_code == 403
        assert client.get("/api/docs").status_code == 403
        assert client.post("/api/docs/blank", json={"title": "x.pdf"}).status_code == 403
        assert client.post("/api/tdocs/new", json={"title": "n.md"}).status_code == 403
        assert client.post("/api/tools/pick-folder").status_code == 403
        assert client.post("/api/lifecycle/ping").status_code == 403
        assert client.post("/api/lifecycle/closing").status_code == 403

        # 3. Wrong bootstrap token & DNS rebinding Host MUST be blocked (403)
        assert client.get("/auth/wrong-token", follow_redirects=False).status_code == 403
        assert client.get("/api/health", headers={"host": "evil.attacker.com"}).status_code == 403

        # 4. Authenticate via valid bootstrap token -> sets sscdoctool_sid HttpOnly; SameSite=Strict
        boot = client.get(f"/auth/{auth.bootstrap_token}", follow_redirects=False)
        assert boot.status_code == 302
        sc = boot.headers.get("set-cookie", "").lower()
        assert SESSION_COOKIE_NAME in sc and "httponly" in sc and "samesite=strict" in sc

        # 5. Fetch session info & CSRF
        sinfo = client.get("/api/session/info")
        assert sinfo.status_code == 200
        info_json = sinfo.json()
        assert info_json["app"] == "sscDocTool"
        csrf = info_json["csrf_token"]
        doc_id = info_json["initial_doc_id"]
        assert doc_id is not None

        # 6. Missing CSRF blocked (403), Cross-Origin blocked (403)
        assert client.post("/api/docs/blank", json={"title": "blocked.pdf"}).status_code == 403
        assert client.post(
            "/api/docs/blank",
            json={"title": "evil.pdf"},
            headers={CSRF_HEADER_NAME: csrf, "origin": "https://evil.com"},
        ).status_code == 403

        # 7. Lifecycle ping (needs CSRF) & closing beacon (cookie + same-origin, no custom header needed)
        headers = {CSRF_HEADER_NAME: csrf}
        assert client.post("/api/lifecycle/ping", headers=headers).status_code == 200
        assert client.post("/api/lifecycle/closing").status_code == 200

        # 8. Static UI assets & zero inline onclick
        idx = client.get("/")
        assert idx.status_code == 200 and "sscDocTool" in idx.text and "onclick=" not in idx.text
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/static/workbench.js").status_code == 200
        assert client.get("/static/style.css").status_code == 200
        assert client.get("/favicon.ico").status_code == 200
        assert client.get("/static/../../etc/passwd").status_code == 404

        # 9. PDF Editor APIs (render, edit-text, find-replace, security audit/sanitize, tour sample)
        png = client.get(f"/api/docs/{doc_id}/pages/1/render?zoom=1.0")
        assert png.status_code == 200 and png.content.startswith(b"\x89PNG")

        lines = client.get(f"/api/docs/{doc_id}/pages/1/text-lines", headers=headers).json()["lines"]
        ln = lines[0]
        assert client.post(
            f"/api/docs/{doc_id}/pages/1/edit-text",
            json={
                "x0_pct": ln["x0_pct"], "y0_pct": ln["y0_pct"],
                "x1_pct": ln["x1_pct"], "y1_pct": ln["y1_pct"],
                "origin_x_pct": ln["origin_x_pct"], "origin_y_pct": ln["origin_y_pct"],
                "new_text": "Merhaba Said ben!",
                "font_size": ln["font_size"], "color": ln["color"],
            },
            headers=headers,
        ).status_code == 200
        assert "Merhaba Said ben!" in client.get(f"/api/docs/{doc_id}/text?page=1", headers=headers).json()["text"]

        fr = client.post(
            f"/api/docs/{doc_id}/find-replace",
            json={"find_text": "Merhaba Said ben!", "replace_text": "Selam Said!"},
            headers=headers,
        )
        assert fr.status_code == 200 and fr.json()["replaced_count"] == 1

        san = client.post(f"/api/docs/{doc_id}/security/sanitize", json={"strip_links": False}, headers=headers)
        assert san.status_code == 200 and san.json()["post_audit"]["risk_level"] == "clean"

        sample = client.post("/api/docs/sample-tour", headers=headers)
        assert sample.status_code == 200 and sample.json()["doc"]["page_count"] == 2
        assert client.post("/api/session/tour-done", headers=headers).status_code == 200

        # 10. Multi-format Document Editor APIs (create, update, format, 1-click to-pdf, export docx)
        td_res = client.post(
            "/api/tdocs/new",
            json={"title": "Notlarim.md", "kind": "md", "content": "# Merhaba\n\nTürkçe belge içeriği: ğüşıöç."},
            headers=headers,
        )
        assert td_res.status_code == 200
        tdoc_id = td_res.json()["doc"]["doc_id"]

        upd = client.put(f"/api/tdocs/{tdoc_id}", json={"content": "# Güncel Başlık\n\nYeni içerik."}, headers=headers)
        assert upd.status_code == 200 and "Güncel Başlık" in upd.json()["doc"]["preview_html"]

        to_pdf = client.post(f"/api/tdocs/{tdoc_id}/to-pdf", headers=headers)
        assert to_pdf.status_code == 200
        conv_pdf_id = to_pdf.json()["doc"]["doc_id"]
        assert to_pdf.json()["doc"]["doc_category"] == "pdf"
        assert "Güncel Başlık" in client.get(f"/api/docs/{conv_pdf_id}/text?page=1", headers=headers).json()["text"]

        exp_docx = client.post(f"/api/tdocs/{tdoc_id}/export/docx", headers=headers)
        assert exp_docx.status_code == 200 and exp_docx.content.startswith(b"PK")

        # 11. Integrated Workbench APIs (/api/tools/pdf, /api/tools/data, /api/tools/security/hash, download token)
        with pdf_path.open("rb") as f1, pdf_path.open("rb") as f2:
            m_res = client.post(
                "/api/tools/pdf",
                data={"action": "merge"},
                files=[("files", ("a.pdf", f1, "application/pdf")), ("files", ("b.pdf", f2, "application/pdf"))],
                headers=headers,
            )
        assert m_res.status_code == 200
        assert m_res.json()["result"]["total_pages"] == 4
        dl_url = m_res.json()["files"][0]["download_url"]
        dl_resp = client.get(dl_url)
        assert dl_resp.status_code == 200 and dl_resp.content.startswith(b"%PDF")

        csv_bytes = b"ad,sehir\nSaid,Istanbul\n"
        d_res = client.post(
            "/api/tools/data",
            data={"target_format": "json"},
            files={"file": ("veri.csv", csv_bytes, "text/csv")},
            headers=headers,
        )
        assert d_res.status_code == 200 and d_res.json()["result"]["rows"] == 1

        h_res = client.post(
            "/api/tools/security/hash",
            files={"file": ("veri.csv", csv_bytes, "text/csv")},
            headers=headers,
        )
        assert h_res.status_code == 200 and len(h_res.json()["result"]["hashes"]["sha256"]) == 64
    finally:
        engine.cleanup()


def test_open_initial_docx_file_in_web_app(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MYTOOLS_DATA_DIR", str(tmp_path / "appdata"))
    docx_path = _create_sample_docx(tmp_path / "acilis.docx")
    web_app, auth, engine = create_app(initial_file=docx_path)
    try:
        client = TestClient(web_app)
        client.get(f"/auth/{auth.bootstrap_token}", follow_redirects=False)
        info = client.get("/api/session/info").json()
        assert info["initial_doc_category"] == "text"
        assert info["initial_doc_id"].startswith("txt_")
    finally:
        engine.cleanup()


# ---------------------------------------------------------------------------
# 4. Integrated Workbench Core Engines (PDF Batch, Image, OCR, Media, Data, Archive, Folder, Security)
# ---------------------------------------------------------------------------
def test_workbench_pdf_batch_pipeline(tmp_path: Path) -> None:
    p1 = _create_sample_pdf(tmp_path / "a.pdf", pages=2, text="Birinci")
    p2 = _create_sample_pdf(tmp_path / "b.pdf", pages=2, text="Ikinci")

    merged = tmp_path / "merged.pdf"
    assert pdf_merge([p1, p2], merged)["total_pages"] == 4
    assert pdf_info(merged)["pages"] == 4

    res_s = pdf_split(merged, tmp_path / "split", ranges="1-2,4")
    assert res_s["count"] == 1 and pdf_info(res_s["outputs"][0])["pages"] == 3

    mod = tmp_path / "mod.pdf"
    assert pdf_modify_pages(merged, mod, rotate_angle=90, rotate_pages="1", delete_pages="4")["pages"] == 3

    comp = tmp_path / "comp.pdf"
    assert Path(pdf_compress(merged, comp, level="balanced")["output"]).is_file()

    wm = tmp_path / "wm.pdf"
    pdf_watermark_and_numbers(merged, wm, watermark_text="TASLAK", add_page_numbers=True)
    assert wm.is_file()

    enc = tmp_path / "enc.pdf"
    pdf_protect(merged, enc, "sifre123")
    assert pdf_info(enc)["needs_pass"] is True

    dec = tmp_path / "dec.pdf"
    pdf_unlock(enc, dec, "sifre123")
    assert pdf_info(dec)["needs_pass"] is False

    clean = tmp_path / "clean.pdf"
    pdf_strip_metadata(p1, clean)
    assert not pdf_info(clean)["metadata"].get("author")

    assert "Birinci" in pdf_extract_text(merged, as_markdown=True)["text"]

    img_out = pdf_to_images(p1, tmp_path / "imgs", fmt="png", dpi=72)
    assert img_out["count"] == 2
    assert images_to_pdf(img_out["outputs"], tmp_path / "back.pdf")["pages"] == 2


def test_workbench_image_and_recipes(tmp_path: Path) -> None:
    i1 = _make_sample_image(tmp_path / "photo1.png", (400, 300), (20, 80, 180))
    i2 = _make_sample_image(tmp_path / "photo2.png", (400, 300), (180, 80, 20))

    assert image_info(i1)["width"] == 400
    out_webp = tmp_path / "out.webp"
    assert image_process(i1, out_webp, target_format="webp", width=200, quality=80, watermark_text="sscDocTool", strip_exif=True)["width"] == 200
    assert image_collage([i1, i2], tmp_path / "collage.png", direction="horizontal")["width"] > 400
    assert generate_favicon_pack(i1, tmp_path / "fav")["count"] == 6
    assert run_recipe("web-images", [i1, i2], tmp_path / "rcp_out", max_width=250)["count"] == 2


def test_workbench_data_archive_folder_security(tmp_path: Path) -> None:
    csv_p = tmp_path / "data.csv"
    csv_p.write_text("ad,yas,sehir\nSaid,28,İstanbul\nAli,31,Ankara\n", encoding="utf-8")
    xlsx_p = tmp_path / "data.xlsx"
    json_p = tmp_path / "data.json"
    md_p = tmp_path / "data.md"
    html_p = tmp_path / "doc.html"
    docx_p = tmp_path / "doc.docx"
    pdf_p = tmp_path / "doc.pdf"

    assert convert_data_file(csv_p, xlsx_p)["rows"] == 2
    assert convert_data_file(xlsx_p, json_p)["rows"] == 2
    assert json.loads(json_p.read_text(encoding="utf-8"))[0]["ad"] == "Said"
    convert_data_file(json_p, md_p)
    assert "| ad | yas | sehir |" in md_p.read_text(encoding="utf-8")
    convert_data_file(md_p, html_p)
    assert "<table" in html_p.read_text(encoding="utf-8")
    convert_data_file(md_p, docx_p)
    assert docx_p.is_file()
    convert_data_file(docx_p, pdf_p)
    with fitz.open(pdf_p) as d:
        assert "İstanbul" in d[0].get_text()

    for ext in ("zip", "tar.gz", "7z"):
        arc = tmp_path / f"bundle.{ext}"
        assert archive_create([csv_p, json_p], arc)["files_added"] == 2
        assert archive_list(arc)["count"] >= 2
        ext_dir = tmp_path / f"ext_{ext.replace('.', '_')}"
        archive_extract(arc, ext_dir)
        assert (ext_dir / "data.csv").is_file()

    fdir = tmp_path / "messy"
    fdir.mkdir()
    (fdir / "Report 1.txt").write_text("same-content", encoding="utf-8")
    (fdir / "Report 2.txt").write_text("same-content", encoding="utf-8")
    (fdir / "unique.json").write_text("{}", encoding="utf-8")

    dups = find_duplicates(fdir)
    assert dups["duplicate_groups"] == 1 and dups["duplicate_files"] == 1
    assert delete_duplicate_files(dups["groups"][0]["duplicates"])["deleted_count"] == 1
    assert bulk_rename(fdir, prefix="2026_", find=" ", replace="_", dry_run=True)["count"] >= 1
    assert bulk_rename(fdir, prefix="2026_", find=" ", replace="_", dry_run=False)["applied"] >= 1
    assert organize_folder(fdir, mode="category", dry_run=False)["moved"] >= 2

    h = compute_hashes(csv_p)
    assert compute_hashes(csv_p, expected=h["hashes"]["sha256"])["verified"] is True

    enc_f = tmp_path / "secret.sscenc"
    dec_f = tmp_path / "secret_dec.csv"
    encrypt_file(csv_p, enc_f, "guclu-parola")
    decrypt_file(enc_f, dec_f, "guclu-parola")
    assert dec_f.read_bytes() == csv_p.read_bytes()

    f1 = tmp_path / "v1.txt"
    f2 = tmp_path / "v2.txt"
    f1.write_text("satir 1\nsatir 2\n", encoding="utf-8")
    f2.write_text("satir 1\nsatir 2 degisti\nsatir 3\n", encoding="utf-8")
    d_diff = diff_text_files(f1, f2)
    assert not d_diff["identical"] and d_diff["added_lines"] >= 2


def test_workbench_media_with_ffmpeg(tmp_path: Path) -> None:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return
    vid = tmp_path / "test.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(vid),
        ],
        check=True,
        capture_output=True,
    )
    info = media_probe(vid)
    assert info["duration_sec"] > 0.5 and info["video"]["width"] == 320
    mp3 = tmp_path / "out.mp3"
    extract_or_convert_audio(vid, mp3)
    assert mp3.is_file() and mp3.stat().st_size > 100
    small_vid = tmp_path / "small.mp4"
    video_convert_compress(vid, small_vid, crf=28, max_height=180)
    assert small_vid.is_file() and small_vid.stat().st_size > 100
    trimmed = tmp_path / "trim.mp4"
    media_trim(vid, trimmed, start="0", duration="0.5")
    assert trimmed.is_file() and trimmed.stat().st_size > 100
    gif = tmp_path / "out.gif"
    video_to_gif(vid, gif, fps=6, width=160)
    assert gif.is_file() and gif.stat().st_size > 100


def test_offline_ocr_on_generated_image(tmp_path: Path) -> None:
    img_path = tmp_path / "ocr_sample.png"
    im = Image.new("RGB", (600, 140), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except Exception:
        font = ImageFont.load_default()
    draw.text((30, 45), "SSCDOCTOOL OCR 2026", fill=(0, 0, 0), font=font)
    im.save(img_path)

    res = run_ocr(img_path)
    assert "SSCDOCTOOL" in res["text"].upper() or "2026" in res["text"]


# ---------------------------------------------------------------------------
# 5. Unified CLI Tests
# ---------------------------------------------------------------------------
def test_sscdoctool_cli_commands(tmp_path: Path) -> None:
    runner = CliRunner()
    v_res = runner.invoke(cli_app, ["--version"])
    assert v_res.exit_code == 0 and "sscDocTool" in v_res.output

    mal = _create_malicious_style_pdf(tmp_path / "cli_mal.pdf")
    r_aud = runner.invoke(cli_app, ["audit", str(mal), "--json"])
    assert r_aud.exit_code == 0 and json.loads(r_aud.output)["risk_level"] == "high"

    clean = tmp_path / "cli_clean.pdf"
    r_san = runner.invoke(cli_app, ["sanitize", str(mal), "-o", str(clean), "--strip-links", "--json"])
    assert r_san.exit_code == 0 and json.loads(r_san.output)["post_audit"]["risk_level"] == "clean"

    sec = _create_sample_pdf(tmp_path / "cli_sec.pdf", text="Merhaba benim adim Said.")
    rep = tmp_path / "cli_rep.pdf"
    r_rep = runner.invoke(
        cli_app, ["replace", str(sec), "-f", "Merhaba benim adim Said.", "-r", "Merhaba Said ben!", "-o", str(rep), "--json"]
    )
    assert r_rep.exit_code == 0 and json.loads(r_rep.output)["replaced_count"] == 2
    with fitz.open(rep) as d:
        txt0 = d[0].get_text().replace("\u00a0", " ")
        assert "Merhaba Said ben!" in txt0
        assert "Merhaba benim adim Said." not in txt0

    red = tmp_path / "cli_red.pdf"
    r_red = runner.invoke(cli_app, ["redact", str(sec), "-q", "Said", "-o", str(red), "--json"])
    assert r_red.exit_code == 0 and json.loads(r_red.output)["redacted_matches"] == 2
    with fitz.open(red) as d:
        assert "Said" not in d[0].get_text()

    # FileCraft subcommands via sscDocTool CLI
    merged = tmp_path / "cli_merged.pdf"
    r_m = runner.invoke(cli_app, ["pdf", "merge", str(sec), str(rep), "-o", str(merged), "--json"])
    assert r_m.exit_code == 0 and json.loads(r_m.output)["total_pages"] == 4

    # doc-convert MD -> DOCX -> PDF
    md_f = tmp_path / "not.md"
    md_f.write_text("# Merhaba\n\nTürkçe test: ğüşıöç\n", encoding="utf-8")
    docx_f = tmp_path / "not.docx"
    pdf_f = tmp_path / "not.pdf"
    assert runner.invoke(cli_app, ["doc-convert", str(md_f), "-o", str(docx_f), "--json"]).exit_code == 0
    assert docx_f.is_file()
    assert runner.invoke(cli_app, ["doc-convert", str(docx_f), "-o", str(pdf_f), "--json"]).exit_code == 0
    assert pdf_f.is_file()

    r_hash = runner.invoke(cli_app, ["security", "hash", str(md_f), "--json"])
    assert r_hash.exit_code == 0 and len(json.loads(r_hash.output)["hashes"]["sha256"]) == 64


# ---------------------------------------------------------------------------
# 6. 3-Tier Smart Font Detection, System Font Registry & Embedded Font Reuse
# ---------------------------------------------------------------------------
def test_smart_font_detection_system_registry_and_embedded_reuse(tmp_path: Path, monkeypatch) -> None:
    from sscdoctool.fonts import clean_pdf_font_name, get_font_registry

    monkeypatch.setenv("MYTOOLS_DATA_DIR", str(tmp_path / "appdata"))

    # 1. System font registry discovers Windows fonts & normalizes PostScript / subset PDF font names
    reg = get_font_registry()
    families = reg.list_families()
    assert len(families) >= 15
    fam_names = {f["family"] for f in families}
    assert "Arial" in fam_names and "Times New Roman" in fam_names and "Georgia" in fam_names
    assert clean_pdf_font_name("BCDEEE+TimesNewRomanPS-BoldMT") == "Times New Roman"
    assert clean_pdf_font_name("ABCDEF+Helvetica-Bold") == "Arial"
    assert reg.find_family("ABCDEF+TimesNewRomanPS-BoldItalicMT") == "Times New Roman"
    assert reg.find_family("Helvetica") == "Arial"

    # 2. PDF with Georgia embedded: detect Georgia, preserve embedded font on edit (Tier 1), and switch font explicitly
    pdf_path = tmp_path / "georgia_doc.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="geo", fontfile=r"C:\Windows\Fonts\georgia.ttf")
    page.insert_text(fitz.Point(72, 110), "Merhaba benim adım Said.", fontsize=15, fontname="geo", color=(0.1, 0.1, 0.1))
    doc.save(pdf_path)
    doc.close()

    web_app, auth, engine = create_app(initial_file=pdf_path)
    try:
        client = TestClient(web_app)
        client.get(f"/auth/{auth.bootstrap_token}", follow_redirects=False)
        sinfo = client.get("/api/session/info").json()
        csrf = sinfo["csrf_token"]
        doc_id = sinfo["initial_doc_id"]
        assert len(sinfo["system_fonts"]) >= 15

        headers = {CSRF_HEADER_NAME: csrf}
        assert len(client.get("/api/fonts", headers=headers).json()["fonts"]) >= 15

        doc_fonts = client.get(f"/api/docs/{doc_id}/fonts", headers=headers).json()["fonts"]
        assert any(f["display_name"] == "Georgia" and f["embedded"] for f in doc_fonts)

        lines = client.get(f"/api/docs/{doc_id}/pages/1/text-lines", headers=headers).json()["lines"]
        ln = lines[0]
        assert ln["font_display"] == "Georgia"
        assert ln["matched_family"] == "Georgia"
        assert ln["match_source"] == "embedded"

        # Tier 1: Auto-edit preserves the exact embedded Georgia font
        ed1 = client.post(
            f"/api/docs/{doc_id}/pages/1/edit-text",
            json={
                "x0_pct": ln["x0_pct"], "y0_pct": ln["y0_pct"],
                "x1_pct": ln["x1_pct"], "y1_pct": ln["y1_pct"],
                "origin_x_pct": ln["origin_x_pct"], "origin_y_pct": ln["origin_y_pct"],
                "new_text": "Merhaba Said ben! ğüşıöç",
                "font_size": ln["font_size"], "color": ln["color"],
                "bold": ln["bold"], "italic": ln["italic"],
                "serif": ln["serif"], "mono": ln["mono"],
                "font_family": None,
                "pdf_font_name": ln["font_name"],
                "original_bold": ln["bold"],
                "original_italic": ln["italic"],
            },
            headers=headers,
        )
        assert ed1.status_code == 200
        assert ed1.json()["doc"]["font_used"]["source"] == "embedded"
        assert ed1.json()["doc"]["font_used"]["matched_name"] == "Georgia"

        # Explicit system font add_text (Times New Roman Bold Italic)
        add_r = client.post(
            f"/api/docs/{doc_id}/pages/1/text",
            json={
                "x_pct": 0.12, "y_pct": 0.25,
                "text": "Özel Sistem Fontu Testi",
                "font_size": 14, "color": "#1d4ed8",
                "bold": True, "italic": True,
                "font_family": "Times New Roman",
            },
            headers=headers,
        )
        assert add_r.status_code == 200
        p1_txt = client.get(f"/api/docs/{doc_id}/text?page=1", headers=headers).json()["text"]
        assert "Merhaba Said ben! ğüşıöç" in p1_txt and "Özel Sistem Fontu Testi" in p1_txt
    finally:
        engine.cleanup()


def test_pdf_merge_natural_sort_and_manual_order(tmp_path: Path, monkeypatch) -> None:
    """Verify PDF merge supports both natural alphanumeric sorting (1, 2, 10) and exact manual order."""
    monkeypatch.setenv("MYTOOLS_DATA_DIR", str(tmp_path / "appdata"))
    p10 = _create_sample_pdf(tmp_path / "sayfa_10.pdf", text="ONUNCU_BELGE", pages=1)
    p2 = _create_sample_pdf(tmp_path / "sayfa_2.pdf", text="IKINCI_BELGE", pages=1)
    p1 = _create_sample_pdf(tmp_path / "sayfa_1.pdf", text="BIRINCI_BELGE", pages=1)

    # 1. Natural sort puts sayfa_1 -> sayfa_2 -> sayfa_10 (not lexicographical 1, 10, 2!)
    out_sorted = tmp_path / "sorted.pdf"
    res_s = pdf_merge([p10, p2, p1], out_sorted, sort_by_name=True)
    assert res_s["order"] == ["sayfa_1.pdf", "sayfa_2.pdf", "sayfa_10.pdf"]
    with fitz.open(out_sorted) as d:
        assert "BIRINCI_BELGE" in d[0].get_text()
        assert "IKINCI_BELGE" in d[1].get_text()
        assert "ONUNCU_BELGE" in d[2].get_text()

    # 2. Manual order (sort_by_name=False) preserves exact user-specified sequence
    out_manual = tmp_path / "manual.pdf"
    res_m = pdf_merge([p2, p10, p1], out_manual, sort_by_name=False)
    assert res_m["order"] == ["sayfa_2.pdf", "sayfa_10.pdf", "sayfa_1.pdf"]
    with fitz.open(out_manual) as d:
        assert "IKINCI_BELGE" in d[0].get_text()
        assert "ONUNCU_BELGE" in d[1].get_text()
        assert "BIRINCI_BELGE" in d[2].get_text()

    # 3. Web API /api/tools/pdf respects exact upload order AND optional sort_by_name=true
    web_app, auth, engine = create_app()
    try:
        client = TestClient(web_app)
        client.get(f"/auth/{auth.bootstrap_token}", follow_redirects=False)
        csrf = client.get("/api/session/info").json()["csrf_token"]
        headers = {CSRF_HEADER_NAME: csrf}

        with p10.open("rb") as f10, p2.open("rb") as f2, p1.open("rb") as f1:
            r_manual = client.post(
                "/api/tools/pdf",
                data={"action": "merge", "sort_by_name": "false"},
                files=[
                    ("files", ("sayfa_10.pdf", f10, "application/pdf")),
                    ("files", ("sayfa_2.pdf", f2, "application/pdf")),
                    ("files", ("sayfa_1.pdf", f1, "application/pdf")),
                ],
                headers=headers,
            )
        assert r_manual.status_code == 200
        assert r_manual.json()["result"]["order"] == ["sayfa_10.pdf", "sayfa_2.pdf", "sayfa_1.pdf"]

        with p10.open("rb") as f10, p2.open("rb") as f2, p1.open("rb") as f1:
            r_auto = client.post(
                "/api/tools/pdf",
                data={"action": "merge", "sort_by_name": "true"},
                files=[
                    ("files", ("sayfa_10.pdf", f10, "application/pdf")),
                    ("files", ("sayfa_2.pdf", f2, "application/pdf")),
                    ("files", ("sayfa_1.pdf", f1, "application/pdf")),
                ],
                headers=headers,
            )
        assert r_auto.status_code == 200
        assert r_auto.json()["result"]["order"] == ["sayfa_1.pdf", "sayfa_2.pdf", "sayfa_10.pdf"]
    finally:
        engine.cleanup()
