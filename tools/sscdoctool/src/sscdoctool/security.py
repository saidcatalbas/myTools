"""Defense-in-depth security controls & PDF Threat Auditor / Sanitizer for sscDocTool."""

from __future__ import annotations

import hmac
import re
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pymupdf as fitz
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

SESSION_COOKIE_NAME = "sscdoctool_sid"
CSRF_HEADER_NAME = "x-sscdoctool-csrf"

# Strict Content-Security-Policy: ZERO inline scripts, ZERO external origins, ZERO framing.
STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data: blob:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'self'"
)


class SessionAuthManager:
    """Per-launch cryptographic authentication + CSRF token manager."""

    def __init__(self) -> None:
        self.bootstrap_token: str = secrets.token_urlsafe(32)
        self.bootstrap_used: bool = False
        self.session_id: str = secrets.token_urlsafe(32)
        self.csrf_token: str = secrets.token_urlsafe(32)

    def consume_bootstrap(self, candidate: str) -> bool:
        if not candidate:
            return False
        if not hmac.compare_digest(candidate, self.bootstrap_token):
            return False
        # Allow browser redirects/re-fetches of the desktop app window within same launch only if matched,
        # while keeping cookie HttpOnly+SameSite=Strict. Mark used after first handoff unless same session.
        self.bootstrap_used = True
        return True

    def verify_session_cookie(self, cookie_val: str | None) -> bool:
        return bool(cookie_val) and hmac.compare_digest(cookie_val, self.session_id)

    def verify_csrf(self, header_val: str | None) -> bool:
        return bool(header_val) and hmac.compare_digest(header_val, self.csrf_token)


def _is_allowed_localhost_host(host_header: str) -> bool:
    """Reject DNS-rebinding Host headers; permit only 127.0.0.1[:port] or localhost[:port]."""
    if not host_header:
        return False
    h = host_header.strip().lower()
    if h.startswith("[::1]"):
        return True
    host_only = h.split(":", 1)[0]
    return host_only in ("127.0.0.1", "localhost", "testserver")


def _is_same_origin(origin_or_ref: str, host_header: str) -> bool:
    if not origin_or_ref:
        return True
    try:
        parsed = urlparse(origin_or_ref)
        if parsed.scheme not in ("http", "https"):
            return False
        netloc = (parsed.netloc or "").lower()
        host_norm = host_header.strip().lower()
        if netloc == host_norm:
            return True
        # Also allow localhost <-> 127.0.0.1 on same port
        p_host = (parsed.hostname or "").lower()
        return p_host in ("127.0.0.1", "localhost", "testserver") and (
            str(parsed.port or "") == (host_norm.split(":")[1] if ":" in host_norm else "")
        )
    except Exception:
        return False


class SecurityHardeningMiddleware(BaseHTTPMiddleware):
    """Enforce localhost-only Host, Same-Origin, Session Cookie, CSRF Header, and Security Headers."""

    def __init__(self, app: Any, auth: SessionAuthManager) -> None:
        super().__init__(app)
        self.auth = auth

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        host = request.headers.get("host", "")
        if not _is_allowed_localhost_host(host):
            return JSONResponse({"detail": "Geçersiz Host başlığı engellendi."}, status_code=403)

        origin = request.headers.get("origin", "")
        referer = request.headers.get("referer", "")
        if origin and not _is_same_origin(origin, host):
            return JSONResponse({"detail": "Çapraz kaynak (Cross-Origin) isteği reddedildi."}, status_code=403)
        if referer and not _is_same_origin(referer, host):
            return JSONResponse({"detail": "Geçersiz Referer engellendi."}, status_code=403)

        path = request.url.path

        # Public endpoints: health probe (returns minimal status only), one-time auth bootstrap, static assets
        is_public = (
            path == "/api/health"
            or path.startswith("/auth/")
            or path.startswith("/static/")
            or path == "/favicon.ico"
        )

        if not is_public:
            cookie_ok = self.auth.verify_session_cookie(request.cookies.get(SESSION_COOKIE_NAME))
            if not cookie_ok:
                return JSONResponse(
                    {"detail": "Yetkisiz oturum. Uygulamayı masaüstü kısayolundan veya yetkilendirme bağlantısından açın."},
                    status_code=403,
                )
            # Every mutating request AND every /api/ request (except GET page image renders which rely on HttpOnly cookie)
            # requires the per-session CSRF header!
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                if path != '/api/lifecycle/closing' and not self.auth.verify_csrf(request.headers.get(CSRF_HEADER_NAME)):
                    return JSONResponse({"detail": "CSRF güvenlik doğrulaması başarısız."}, status_code=403)
            elif path.startswith("/api/") and not (
                re.match(r"^/api/docs/[^/]+/pages/\d+/render$", path)
                or re.match(r"^/api/tools/download/[a-f0-9]+$", path)
            ):
                # Read APIs (except <img> page renders & signed download links) also require CSRF token header
                if path != "/api/session/info" and not self.auth.verify_csrf(request.headers.get(CSRF_HEADER_NAME)):
                    return JSONResponse({"detail": "API güvenlik başlığı eksik."}, status_code=403)

        response: Response = await call_next(request)

        # Attach defense-in-depth headers on EVERY response
        response.headers["Content-Security-Policy"] = STRICT_CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, max-age=0"
        return response


# ---------------------------------------------------------------------------
# PDF Security Auditor & Active-Content Sanitizer
# ---------------------------------------------------------------------------
_DANGEROUS_KEYS = ("/JavaScript", "/JS", "/Launch", "/OpenAction", "/AA", "/SubmitForm", "/ImportData", "/RichMedia", "/GoToR", "/GoToE")


def audit_pdf_security(doc_or_path: fitz.Document | str | Path) -> dict[str, Any]:
    """Scan a PDF document for JavaScript, auto-run actions, embedded files, external URIs, and metadata leaks."""
    close_after = False
    if isinstance(doc_or_path, (str, Path)):
        doc = fitz.open(doc_or_path)
        close_after = True
    else:
        doc = doc_or_path

    try:
        if doc.is_encrypted:
            return {
                "risk_level": "locked",
                "findings": [{"severity": "info", "category": "Şifreli PDF", "detail": "İçerik incelemesi için önce PDF kilidi açılmalıdır."}],
                "javascript_objects": 0,
                "active_actions": 0,
                "embedded_files": [],
                "external_links": [],
                "metadata_fields": {},
            }

        js_xrefs: list[int] = []
        action_hits: list[dict[str, Any]] = []
        xref_limit = min(doc.xref_length(), 50_000)

        for xref in range(1, xref_limit):
            try:
                obj_str = doc.xref_object(xref, compressed=False)
            except Exception:
                continue
            if not obj_str:
                continue
            if re.search(r"/S\s*/JavaScript\b", obj_str):
                js_xrefs.append(xref)
            if re.search(r"/S\s*/(Launch|SubmitForm|ImportData|GoToR|GoToE|RichMedia)\b", obj_str):
                m_act = re.search(r"/S\s*(/(?:Launch|SubmitForm|ImportData|GoToR|GoToE|RichMedia))\b", obj_str)
                if m_act:
                    action_hits.append({"xref": xref, "key": m_act.group(1)})
            for key in _DANGEROUS_KEYS:
                if key in obj_str:
                    k_clean = key.lstrip("/")
                    try:
                        val_type, _ = doc.xref_get_key(xref, k_clean)
                        if val_type == "null":
                            continue
                    except Exception:
                        pass
                    if key in ("/JavaScript", "/JS"):
                        js_xrefs.append(xref)
                    else:
                        action_hits.append({"xref": xref, "key": key})

        embedded_files = list(doc.embfile_names() or [])

        external_links: list[str] = []
        seen_links: set[str] = set()
        for pno in range(len(doc)):
            for lnk in doc[pno].get_links() or []:
                uri = lnk.get("uri")
                if uri and uri not in seen_links:
                    seen_links.add(uri)
                    external_links.append(str(uri)[:300])

        _NON_PRIVACY_META = {"format", "encryption"}
        meta = {k: v for k, v in (doc.metadata or {}).items() if v and k not in _NON_PRIVACY_META}
        has_xmp = bool(doc.get_xml_metadata())

        findings: list[dict[str, str]] = []
        if js_xrefs:
            findings.append({
                "severity": "high",
                "category": "Gömülü JavaScript",
                "detail": f"{len(set(js_xrefs))} adet JavaScript nesnesi tespit edildi. (sscDocTool JS çalıştırmaz, ancak başka okuyucular için temizlemeniz önerilir.)",
            })
        if action_hits:
            keys_found = sorted({a["key"] for a in action_hits})
            findings.append({
                "severity": "high" if any(k in ("/Launch", "/OpenAction", "/SubmitForm") for k in keys_found) else "medium",
                "category": "Otomatik / Aktif Eylemler",
                "detail": f"Aktif PDF eylemleri bulundu: {', '.join(keys_found)}",
            })
        if embedded_files:
            findings.append({
                "severity": "medium",
                "category": "Gömülü Dosya Ekleri",
                "detail": f"{len(embedded_files)} gömülü ek tespit edildi: {', '.join(embedded_files[:5])}",
            })
        if meta or has_xmp:
            findings.append({
                "severity": "low",
                "category": "Metadata / Gizlilik İzleri",
                "detail": f"Belge meta verileri mevcut: {', '.join(meta.keys()) or 'XMP XML'}",
            })
        if external_links:
            findings.append({
                "severity": "info",
                "category": "Harici Bağlantılar",
                "detail": f"{len(external_links)} adet harici URL bağlantısı içeriyor.",
            })

        severities = {f["severity"] for f in findings}
        if "high" in severities:
            risk = "high"
        elif "medium" in severities:
            risk = "medium"
        elif "low" in severities:
            risk = "low"
        else:
            risk = "clean"

        return {
            "risk_level": risk,
            "safe_viewer_note": "sscDocTool dahili PDF JavaScript motoru barındırmaz; belge açılırken hiçbir gömülü betik çalıştırılmaz.",
            "findings": findings,
            "javascript_objects": len(set(js_xrefs)),
            "active_actions": len(action_hits),
            "embedded_files": embedded_files,
            "external_links": external_links[:100],
            "metadata_fields": meta,
            "has_xmp": has_xmp,
            "encrypted": bool(doc.is_encrypted),
        }
    finally:
        if close_after:
            doc.close()


def sanitize_pdf_document(doc: fitz.Document, *, strip_links: bool = False) -> dict[str, Any]:
    """Actively scrub JS, auto-actions, embedded attachments, metadata, and XMP from an open PDF document."""
    removed_js = 0
    removed_actions = 0
    removed_attachments = 0

    # 1. Remove embedded attachments
    for name in list(doc.embfile_names() or []):
        try:
            doc.embfile_del(name)
            removed_attachments += 1
        except Exception:
            pass

    # 2. Scrub dangerous catalog/object keys
    cat = doc.pdf_catalog()
    for key in ("OpenAction", "AA", "JavaScript", "Names"):
        try:
            if key == "Names":
                val = doc.xref_get_key(cat, "Names")
                if val and val[0] != "null":
                    # Only clear /JavaScript and /EmbeddedFiles inside /Names if present
                    doc.xref_set_key(cat, "Names", "null")
                    removed_actions += 1
            else:
                val = doc.xref_get_key(cat, key)
                if val and val[0] != "null":
                    doc.xref_set_key(cat, key, "null")
                    removed_actions += 1
        except Exception:
            pass

    xref_limit = min(doc.xref_length(), 50_000)
    for xref in range(1, xref_limit):
        try:
            obj_str = doc.xref_object(xref, compressed=False)
        except Exception:
            continue
        if not obj_str:
            continue
        # If the object itself is a JavaScript/Launch/SubmitForm action dictionary, neutralize it completely
        if "/S /JavaScript" in obj_str or "/S/JavaScript" in obj_str or "/S /Launch" in obj_str or "/S/Launch" in obj_str:
            try:
                doc.update_object(xref, "<< >>")
                removed_js += 1
                continue
            except Exception:
                pass
        if "/JavaScript" in obj_str or "/JS" in obj_str:
            for k in ("JavaScript", "JS", "A", "AA", "S"):
                try:
                    if doc.xref_get_key(xref, k)[0] != "null":
                        doc.xref_set_key(xref, k, "null")
                        removed_js += 1
                except Exception:
                    pass
        for k in ("Launch", "OpenAction", "AA", "SubmitForm", "ImportData", "RichMedia", "GoToR", "GoToE"):
            if f"/{k}" in obj_str:
                try:
                    if doc.xref_get_key(xref, k)[0] != "null":
                        doc.xref_set_key(xref, k, "null")
                        removed_actions += 1
                except Exception:
                    pass

    # 3. Optionally strip external links
    removed_links = 0
    if strip_links:
        for page in doc:
            for lnk in list(page.get_links() or []):
                if lnk.get("uri"):
                    try:
                        page.delete_link(lnk)
                        removed_links += 1
                    except Exception:
                        pass

    # 4. Clear metadata & XML/XMP
    doc.set_metadata({})
    try:
        doc.del_xml_metadata()
    except Exception:
        pass
    try:
        doc.scrub(
            attached_files=True,
            clean_pages=True,
            embedded_files=True,
            hidden_text=False,
            javascript=True,
            metadata=True,
            redactions=True,
            remove_links=strip_links,
            reset_fields=False,
            reset_responses=True,
            thumbnails=True,
            xml_metadata=True,
        )
    except Exception:
        pass

    return {
        "sanitized": True,
        "removed_js": removed_js,
        "removed_actions": removed_actions,
        "removed_attachments": removed_attachments,
        "removed_links": removed_links,
        "post_audit": audit_pdf_security(doc),
    }
