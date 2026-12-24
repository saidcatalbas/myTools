"""Comprehensive functional & security tests for PDFStudio (Reader, Editor, Redaction, Sanitizer, CSRF/CSP/Host)."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image
from typer.testing import CliRunner

from pdfstudio.cli import app as cli_app
from pdfstudio.engine import PdfStudioEngine
from pdfstudio.security import CSRF_HEADER_NAME, audit_pdf_security, sanitize_pdf_document
from pdfstudio.web import create_app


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
    """Create a PDF with embedded JS OpenAction, attachment, and metadata for security audit/sanitize testing."""
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Malicious action test document")
    p.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(72, 60, 220, 85), "uri": "https://evil.example.test"})
    doc.set_metadata({"author": "LeakUser", "creator": "LeakyTool"})
    doc.embfile_add("payload.txt", b"hidden attachment data", filename="payload.txt")
    # Inject a PDF OpenAction JavaScript dictionary into the catalog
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
    eng = PdfStudioEngine()
    try:
        info = eng.open_path(pdf_path)
        doc_id = info["doc_id"]

        # Find exact coords of secret text and permanently redact it
        hits = eng.search_text(doc_id, "GIZLI_TC_98765432100")
        assert hits["total_matches"] == 2
        m = hits["matches"][0]
        eng.apply_true_redaction(
            doc_id, 1,
            x0_pct=m["x0_pct"], y0_pct=m["y0_pct"], x1_pct=m["x1_pct"], y1_pct=m["y1_pct"],
            fill_color="#000000",
        )
        # Verify secret text is DESTROYED on page 1 (cannot be copy-pasted!)
        p1_txt = eng.get_page_text(doc_id, page_num=1)["text"]
        assert "GIZLI_TC_98765432100" not in p1_txt

        # Add Turkish Unicode text, highlight, shape, ink, sticky note
        eng.add_text(doc_id, 1, x_pct=0.1, y_pct=0.3, text="Şemsi Paşa ğüşıöçĞÜŞİÖÇ", font_size=14, bold=True)
        p1_after = eng.get_page_text(doc_id, page_num=1)["text"]
        assert "Şemsi" in p1_after and "ğüşıöç" in p1_after

        eng.add_highlight(doc_id, 1, x0_pct=0.1, y0_pct=0.28, x1_pct=0.5, y1_pct=0.35)
        eng.add_shape(doc_id, 1, shape="arrow", x0_pct=0.1, y0_pct=0.4, x1_pct=0.4, y1_pct=0.5)
        eng.add_ink_drawing(doc_id, 1, strokes=[[[0.1, 0.6], [0.2, 0.65], [0.3, 0.6]]])
        eng.add_sticky_note(doc_id, 1, x_pct=0.6, y_pct=0.2, note_text="Kontrol edildi")

        # Undo & Redo
        sess = eng.get(doc_id)
        assert sess.undo() is True
        assert sess.redo() is True

        # Page ops: duplicate, rotate, insert blank, reorder, delete, extract
        d1 = eng.duplicate_page(doc_id, 1)
        assert d1["page_count"] == 3
        eng.rotate_page(doc_id, 1, delta=90)
        d2 = eng.insert_blank_page(doc_id, after_page=2)
        assert d2["page_count"] == 4
        d3 = eng.reorder_pages(doc_id, [4, 3, 2, 1])
        assert d3["page_count"] == 4
        d4 = eng.delete_page(doc_id, 4)
        assert d4["page_count"] == 3
        extracted = eng.extract_pages_bytes(doc_id, [1, 2])
        with fitz.open(stream=extracted, filetype="pdf") as ex_doc:
            assert len(ex_doc) == 2

        # Watermark, compress, atomic save with AES-256 encryption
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


def test_forms_and_signatures(tmp_path: Path) -> None:
    form_pdf = _create_form_pdf(tmp_path / "form.pdf")
    eng = PdfStudioEngine()
    try:
        info = eng.open_path(form_pdf)
        doc_id = info["doc_id"]
        assert info["has_forms"] is True and info["forms_count"] == 1
        fields = eng.list_form_fields(doc_id)
        assert fields[0]["name"] == "ad_soyad"

        res = eng.fill_form_fields(doc_id, {"ad_soyad": "Said Çatalbaş"}, flatten=True)
        assert res["updated_fields"] == 1

        # Save & place signature (re-encoded safely through Pillow)
        buf = io.BytesIO()
        Image.new("RGBA", (120, 40), (0, 0, 180, 200)).save(buf, format="PNG")
        data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        sig = eng.save_signature("test_sig", data_url)
        assert sig["id"] == "test_sig"
        eng.add_image_or_signature(doc_id, 1, image_bytes=buf.getvalue(), x0_pct=0.5, y0_pct=0.7, x1_pct=0.8, y1_pct=0.8)
        assert eng.delete_signature("test_sig") is True
    finally:
        eng.cleanup()


def test_web_security_hardening_and_api_flow(tmp_path: Path) -> None:
    pdf_path = _create_sample_pdf(tmp_path / "web_test.pdf")
    web_app, auth, engine = create_app(initial_file=pdf_path)
    try:
        client = TestClient(web_app)

        # 1. Health is public & includes strict security headers
        h = client.get("/api/health")
        assert h.status_code == 200
        assert "script-src 'self'" in h.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in h.headers["content-security-policy"]
        assert h.headers["x-frame-options"] == "DENY"
        assert h.headers["x-content-type-options"] == "nosniff"
        assert h.headers["referrer-policy"] == "no-referrer"

        # 2. Unauthenticated requests MUST be blocked (403)
        assert client.get("/").status_code == 403
        assert client.get("/api/session/info").status_code == 403
        assert client.get("/api/docs").status_code == 403
        assert client.post("/api/docs/blank", json={"title": "x.pdf"}).status_code == 403

        # 3. Wrong bootstrap token MUST be blocked (403)
        assert client.get("/auth/invalid-token-123", follow_redirects=False).status_code == 403

        # 4. DNS Rebinding Host header MUST be blocked (403)
        assert client.get("/api/health", headers={"host": "evil.attacker.com"}).status_code == 403

        # 5. Authenticate via valid one-time bootstrap token -> sets HttpOnly SameSite=Strict cookie
        boot = client.get(f"/auth/{auth.bootstrap_token}", follow_redirects=False)
        assert boot.status_code == 302
        set_cookie = boot.headers.get("set-cookie", "").lower()
        assert "httponly" in set_cookie and "samesite=strict" in set_cookie

        # 6. Fetch session info & CSRF token
        sinfo = client.get("/api/session/info")
        assert sinfo.status_code == 200
        csrf = sinfo.json()["csrf_token"]
        doc_id = sinfo.json()["initial_doc_id"]
        assert doc_id is not None

        # 7. Missing CSRF header on mutating endpoint MUST be blocked (403) even with valid cookie!
        assert client.post("/api/docs/blank", json={"title": "blocked.pdf"}).status_code == 403

        # 8. Cross-Origin request MUST be blocked (403) even with valid cookie + CSRF!
        assert client.post(
            "/api/docs/blank",
            json={"title": "evil.pdf"},
            headers={CSRF_HEADER_NAME: csrf, "origin": "https://evil.com"},
        ).status_code == 403

        # 9. Valid authenticated + CSRF-protected operations succeed cleanly!
        headers = {CSRF_HEADER_NAME: csrf}
        page_png = client.get(f"/api/docs/{doc_id}/pages/1/render?zoom=1.0")
        assert page_png.status_code == 200 and page_png.content.startswith(b"\x89PNG")

        audit_res = client.get(f"/api/docs/{doc_id}/security/audit", headers=headers)
        assert audit_res.status_code == 200 and audit_res.json()["risk_level"] == "low"

        san_res = client.post(f"/api/docs/{doc_id}/security/sanitize", json={"strip_links": False}, headers=headers)
        assert san_res.status_code == 200 and san_res.json()["post_audit"]["risk_level"] == "clean"

        # 10. Static assets serve cleanly and index HTML has ZERO inline scripts
        idx_html = client.get("/")
        assert idx_html.status_code == 200 and "PDFStudio" in idx_html.text
        assert "onclick=" not in idx_html.text
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/static/style.css").status_code == 200
        assert client.get("/static/../../etc/passwd").status_code == 404
    finally:
        engine.cleanup()


def test_pdfstudio_cli_commands(tmp_path: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(cli_app, ["--version"]).exit_code == 0

    mal = _create_malicious_style_pdf(tmp_path / "cli_mal.pdf")
    r_aud = runner.invoke(cli_app, ["audit", str(mal), "--json"])
    assert r_aud.exit_code == 0 and json.loads(r_aud.output)["risk_level"] == "high"

    clean = tmp_path / "cli_clean.pdf"
    r_san = runner.invoke(cli_app, ["sanitize", str(mal), "-o", str(clean), "--strip-links", "--json"])
    assert r_san.exit_code == 0 and json.loads(r_san.output)["post_audit"]["risk_level"] == "clean"

    sec = _create_sample_pdf(tmp_path / "cli_sec.pdf", text="TCNO_11223344556")
    red = tmp_path / "cli_red.pdf"
    r_red = runner.invoke(cli_app, ["redact", str(sec), "-q", "TCNO_11223344556", "-o", str(red), "--json"])
    assert r_red.exit_code == 0 and json.loads(r_red.output)["redacted_matches"] == 2
    with fitz.open(red) as d:
        assert "TCNO_11223344556" not in d[0].get_text()
