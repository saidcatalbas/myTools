# GEMINI.md — myTools Project Guide

This repository (`saidcatalbas/myTools`, private) contains a local-first, privacy-focused suite of 3 Windows desktop (`.exe`) and CLI productivity tools built in Python 3.12 + FastAPI + Typer.

## 1. Suite Architecture

| Tool | Source Root | Executables (`dist/`) | Purpose |
|---|---|---|---|
| **sscDocTool** | `tools/sscdoctool/` | `dist/sscdoctool/sscDocTool.exe` (`WINDOWS_GUI`, PE `2`) + `sscDocTool-cli.exe` (`WINDOWS_CUI`, PE `3`) | Flagship PDF reader & in-place editor, multi-format document editor (`.docx`, `.md`, `.txt`, `.csv`, `.json`, `.yaml`, `.xlsx`, `.html`, code), and all-in-one File Workbench (batch PDF, images, offline RapidOCR, FFmpeg media, data conversion, ZIP/TAR.GZ/7Z archives, folder bulk rename / SHA-256 duplicates / organizer, hash / AES-256-GCM / diff, recipes). Replaces legacy `PDFStudio` and `FileCraft`. |
| **MindVault** | `tools/mindvault/` | `dist/mindvault/mindvault.exe` | Personal knowledge archive: Markdown notes, Web Clipper, PDF/DOCX/folder indexer, SQLite FTS5 + TF-IDF search, wiki-link graph, RAG Q&A (Ollama / API / offline), Obsidian Markdown export. |
| **BriefCast** | `tools/briefcast/` | `dist/briefcast/briefcast.exe` | Local audio/video/meeting summarizer: `faster-whisper` transcription, YouTube (`yt-dlp`) & mic input, Ollama / API / offline summarizer, direct MindVault save bridge. |
| **Shared** | `shared/mytools_common/` | — | Config (`%LOCALAPPDATA%\myTools\config.json`), paths, FFmpeg/Edge discovery, zero-orphan desktop launcher (`launcher.py`), safe filenames. |

User data, SQLite databases, Whisper models, signatures, and settings live **strictly outside the repo** under `%LOCALAPPDATA%\myTools\` (overridable via `MYTOOLS_DATA_DIR` for test isolation).

---

## 2. Standing User Preferences & Workflow Rules

- **Language:** Communicate with the user in concise, natural Turkish; use English for code identifiers, commit messages, and technical symbols.
- **Auto-Sync to GitHub:** After every completed update, commit cleanly and push to `origin main` without asking. Whenever compiled `.exe` binaries change, also refresh the GitHub Release asset (`gh release upload v2.0.0 ... --clobber` or publish a new version tag) using a UTF-8 `--notes-file` if creating a new release.
- **Never Commit Ignored/Local Artifacts:** Never commit `dist/`, `build/`, `.venv/`, `.db`/`.sqlite`, secrets, or personal data.
- **Windows Shell & Encoding:** This environment uses Windows PowerShell 5.1 (`;` instead of `&&`/`||`, check `$LASTEXITCODE`). Never use PowerShell `Get-Content`/`Set-Content` without `-Encoding UTF8` on files containing Turkish characters (`ğüşıöçĞÜŞİÖÇ`).
- **Disk Hygiene:** Place any temporary staging/sandbox folders outside the repo on `D:\` (never `C:\`) and delete them immediately after finishing.

---

## 3. Security Invariants (Mandatory for `sscDocTool`)

1. **Loopback & Origin Hardening (`tools/sscdoctool/src/sscdoctool/security.py`):**
   - Bind exclusively to `127.0.0.1` on an ephemeral port.
   - Reject non-localhost `Host` headers (DNS rebinding → `403`) and cross-origin `Origin`/`Referer` headers (`403`).
   - One-time `/auth/{token}` bootstrap sets `sscdoctool_sid` (`HttpOnly; SameSite=Strict`).
   - Enforce per-session `X-sscDocTool-CSRF` on all API routes (except `/api/health`, `/api/session/info`, `/api/lifecycle/closing` beacon which still requires valid cookie + same-origin, and cookie-authenticated image render / signed download routes).
2. **Strict CSP & Zero XSS:**
   - `script-src 'self'; style-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'`.
   - **ZERO** inline `<script>`, **ZERO** `onclick=` handlers, and **ZERO** `innerHTML` with untrusted content (build DOM with `document.createElement` + `textContent`).
   - Render document HTML previews only inside `<iframe sandbox="" srcdoc="...">` with `<script>` stripped server-side.
3. **PDF Safety:**
   - Never execute embedded PDF JavaScript (render pages strictly as raster PNGs via PyMuPDF with `MAX_RENDER_DIM_PX = 4200`).
   - Maintain PDF Threat Auditor (`audit_pdf_security`) and active-content Sanitizer (`sanitize_pdf_document`), permanent text/pixel redaction (`apply_true_redaction`), AES-256 encryption, and atomic file writes (`os.replace`).

---

## 4. Zero-Orphan Exit & Windowless EXE Rules

- **Zero Background Processes on Close (`shared/mytools_common/launcher.py`):**
  - Spawn Edge `--app=...` with a fresh temporary `--user-data-dir`, background-mode/startup-boost disabled, and assign it to a **Win32 Job Object** (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000`) so closing cleanly terminates its isolated child tree (renderer, GPU, crashpad) without touching the user's normal browser windows.
  - Pair with `/api/lifecycle/ping` (1.5s heartbeat) + `pagehide`/`beforeunload` `sendBeacon("/api/lifecycle/closing")` (1.2s grace for F5 reloads) + `engine.cleanup()` + `os._exit(0)` in GUI mode (skipped when `"pytest" in sys.modules`).
- **PyInstaller `--windowed` Guards:**
  - `sys.stdout` and `sys.stderr` are `None` in GUI-subsystem EXEs (`sscDocTool.exe`). Always guard both to `os.devnull` and pass `log_config=None` to `uvicorn.Config`.
  - Keep dual-target `tools/sscdoctool/sscdoctool.spec`: `sscDocTool.exe` (`console=False`, PE subsystem `2`) + `sscDocTool-cli.exe` (`console=True`, PE subsystem `3`) sharing one `_internal` directory (`--onedir` for sub-second startup).

---

## 5. Technical Pitfalls & Domain Conventions

- **PyMuPDF (`pymupdf`):** Always `import pymupdf as fitz` (avoid `import fitz` FutureWarning). After `doc.authenticate(pw)`, check `doc.is_encrypted` (not `doc.needs_pass`).
- **In-Place PDF Text Editing (`engine.py` & `fonts.py`):**
  - Resolve fonts via `resolve_font_for_page` **before** calling `page.apply_redactions(...)` so Tier 1 embedded PDF font buffers remain extractable even when editing the last line using that font.
  - 3-tier font resolution: **Tier 1** embedded PDF font buffer (verified via `has_glyph`) → **Tier 2** exact/aliased Windows system font (`SystemFontRegistry`, `.ttf`/`.otf`/`.ttc`, note PyMuPDF attribute is `is_monospaced`, NOT `is_mono`; do not strip `"Roman"` from `"Times New Roman"`) → **Tier 3** Turkish Unicode fallback.
  - Windows TrueType fonts (`arial.ttf`, `times.ttf`, `calibri.ttf`, `georgia.ttf`, `consola.ttf`) emit `\u00a0` in raw MuPDF `get_text()`; normalize `\u00a0` → `" "` in text extraction and line reading.
  - Use `page.add_redact_annot(rect, fill=False)` + `page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)` so colored backgrounds/shading survive edits.
- **PDF Merge Ordering:** Multi-file PDF/image queues auto-sort naturally (`Intl.Collator("tr", { numeric: true })` in UI, `natural_sort_key` in `pdf_ops.py`) and preserve exact manual drag-and-drop / up-down user order on submit.
- **Persistent Tour State:** Edge uses a fresh temp profile each run so `localStorage` resets; persist `sscdoctool_tour_done` in `%LOCALAPPDATA%\myTools\config.json` via `/api/session/tour-done`. Always isolate `MYTOOLS_DATA_DIR` with `monkeypatch.setenv` in pytest.

---

## 6. UI Design System (Strict Anti-Slop Standard)

All UI work in `tools/sscdoctool/src/sscdoctool/static/` must obey:
- **Bans:** Zero purple/indigo/violet/pink gradients, zero CSS `linear-gradient`/`radial-gradient`, zero neon/glow shadows, zero `backdrop-filter` glassmorphism, zero card-in-card nesting, zero symmetric 3-column icon-circle feature grids, zero decorative emojis, zero colored pill/badge spam, zero generic AI marketing copy.
- **Palette (~90% neutral + 1 accent):**
  - Dark (default): `#111113` app surface, `#161618` panels, `#0D0D0F` matte desk, `#ECECEF` ink, `#A1A1AA` secondary ink, `rgba(255,255,255,0.08)` 1px hairlines.
  - Light: `#F7F5F2` warm paper, `#FBF9F6` panels, `#141413` ink, `#57554F` secondary ink, `rgba(20,20,19,0.10)` 1px hairlines.
  - Single Accent: Warm architectural brass `#C9972C` (dark) / `#9A6B12` (light), matching the **Obsidian Gold** multi-size `favicon.ico` — reserved for primary CTAs, active underlines, and focus-visible rings.
- **Typography & Layout:** Editorial serif headings (`Georgia`, tight `-0.025em` tracking), airy sans body (`Segoe UI Variable Text`, `1.55` line-height), monospace `Consolas` with `tabular-nums` for numbers/indices/shortcuts, wide-tracked uppercase eyebrows, asymmetric layouts (`1.35fr / 0.9fr`), single hairline icon weight (`stroke-width: 1.5`), and crisp `140ms ease` transitions.

---

## 7. Build, Test & Verification Commands

```powershell
# Run full automated test suite (sscDocTool + MindVault + BriefCast)
.\.venv\Scripts\pytest.exe -v

# Validate frontend JS syntax
node --check tools\sscdoctool\src\sscdoctool\static\app.js
node --check tools\sscdoctool\src\sscdoctool\static\workbench.js

# Build executables (--onedir default; targets: all | sscdoctool | mindvault | briefcast)
powershell -ExecutionPolicy Bypass -File .\build_all.ps1 -Target sscdoctool

# Register dist/ tool folders on User PATH (removes obsolete paths)
powershell -ExecutionPolicy Bypass -File .\install_cli.ps1
```
