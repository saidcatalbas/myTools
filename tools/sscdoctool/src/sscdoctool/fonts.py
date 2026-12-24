"""3-Tier Smart PDF Font Detection, Windows System Font Registry, and Embedded Font Resolver for sscDocTool."""

from __future__ import annotations

import hashlib
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz

_TR_CHARS = "ğüşıöçĞÜŞİÖÇ"
_LATIN_PROBE = "AaEeIiOoUu"

_EXCLUDED_FONT_TOKENS = (
    "symbol",
    "wingding",
    "webding",
    "marlett",
    "mdl2",
    "fluent icons",
    "emoji",
    "hololens",
    "bookshelf",
    "mt extra",
    "segoe ui historic",
    "segoe ui symbol",
    "math",
)

# Common PostScript / PDF / LaTeX font names mapped to clean Windows family names
_PDF_FONT_ALIASES: dict[str, str] = {
    "helvetica": "Arial",
    "helv": "Arial",
    "arialmt": "Arial",
    "arial": "Arial",
    "nimbussans": "Arial",
    "nimbussansl": "Arial",
    "liberation sans": "Arial",
    "liberationsans": "Arial",
    "times": "Times New Roman",
    "timesroman": "Times New Roman",
    "timesnewroman": "Times New Roman",
    "timesnewromanps": "Times New Roman",
    "timesnewromanpsmt": "Times New Roman",
    "nimbusroman": "Times New Roman",
    "nimbusromno9l": "Times New Roman",
    "liberationserif": "Times New Roman",
    "cmr": "Times New Roman",
    "cmbx": "Times New Roman",
    "cmti": "Times New Roman",
    "lmroman": "Times New Roman",
    "courier": "Courier New",
    "cour": "Courier New",
    "couriernew": "Courier New",
    "couriernewps": "Courier New",
    "couriernewpsmt": "Courier New",
    "nimbusmono": "Courier New",
    "cmtt": "Courier New",
    "consolas": "Consolas",
    "consola": "Consolas",
    "lucidaconsole": "Lucida Console",
    "calibri": "Calibri",
    "cambria": "Cambria",
    "candara": "Candara",
    "corbel": "Corbel",
    "constantia": "Constantia",
    "georgia": "Georgia",
    "garamond": "Garamond",
    "ebgaramond": "Garamond",
    "palatino": "Palatino Linotype",
    "palatinolinotype": "Palatino Linotype",
    "bookantiqua": "Book Antiqua",
    "bookman": "Bookman Old Style",
    "bookmanoldstyle": "Bookman Old Style",
    "centurygothic": "Century Gothic",
    "avantgarde": "Century Gothic",
    "segoeui": "Segoe UI",
    "tahoma": "Tahoma",
    "verdana": "Verdana",
    "trebuchet": "Trebuchet MS",
    "trebuchetms": "Trebuchet MS",
    "comicsans": "Comic Sans MS",
    "comicsansms": "Comic Sans MS",
    "impact": "Impact",
    "arialnarrow": "Arial Narrow",
    "bahnschrift": "Bahnschrift",
    "franklingothic": "Franklin Gothic",
    "aptos": "Aptos",
}

_POPULAR_FAMILIES = [
    "Times New Roman",
    "Arial",
    "Calibri",
    "Segoe UI",
    "Cambria",
    "Georgia",
    "Verdana",
    "Tahoma",
    "Trebuchet MS",
    "Consolas",
    "Courier New",
    "Garamond",
    "Palatino Linotype",
    "Book Antiqua",
    "Century Gothic",
    "Candara",
    "Constantia",
    "Corbel",
    "Lucida Console",
    "Arial Narrow",
]

_SUBSET_RE = re.compile(r"^[A-Z]{6}\+")
_TRAILING_STYLE_RE = re.compile(
    r"(?:[\s,_-]+(?:Bold\s*Italic|Bold\s*Oblique|Semi\s*Bold|Demi\s*Bold|Extra\s*Bold|"
    r"Extra\s*Light|Semi\s*Light|Ultra\s*Light|Regular|Normal|Medium|Bold|Italic|"
    r"Oblique|Slanted|Semibold|Demibold|Light|Thin|Black|Heavy|MT|PSMT|PS|Std|Pro|WGL|LT|OTF|TTF))+$",
    re.I,
)
_CAMEL_STYLE_RE = re.compile(
    r"(BoldItalic|BoldOblique|BoldMT|ItalicMT|BoldItalicMT|PSMT|PS|Regular|Bold|Italic|Oblique|Light|Medium|Semibold|MT)$",
    re.I,
)
_WEIGHT_PENALTY_RE = re.compile(r"\b(light|semilight|extralight|thin|hairline|black|heavy|ultra|extra|condensed|compressed)\b", re.I)


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def clean_pdf_font_name(raw_font: str) -> str:
    """Strip PDF subset tags (ABCDEF+), PostScript suffixes (PSMT), and style words to get readable family name."""
    s = _SUBSET_RE.sub("", (raw_font or "").strip())
    if not s:
        return ""
    # Strip hyphenated "-Roman" (e.g. "Times-Roman") without touching "Times New Roman"
    s = re.sub(r"-Roman$", "", s, flags=re.I)
    s = s.replace("_", " ")
    # Repeatedly strip trailing style/PostScript tokens
    prev = None
    while prev != s:
        prev = s
        s = _TRAILING_STYLE_RE.sub("", s).strip(" -_,")
    # Strip camelCase suffixes like TimesNewRomanPS-BoldMT or ArialMT
    if " " not in s:
        prev = None
        while prev != s:
            prev = s
            s = _CAMEL_STYLE_RE.sub("", s).strip(" -_,")
    # Map well-known compact names to readable display names
    nk = _norm_key(s)
    if nk in _PDF_FONT_ALIASES:
        return _PDF_FONT_ALIASES[nk]
    # Split CamelCase if no spaces (e.g. "TimesNewRoman" -> "Times New Roman")
    if " " not in s and len(s) > 4:
        spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
        nk2 = _norm_key(spaced)
        if nk2 in _PDF_FONT_ALIASES:
            return _PDF_FONT_ALIASES[nk2]
        return spaced.strip()
    return re.sub(r"\s{2,}", " ", s).strip()


def _normalize_system_family(raw_font_name: str, file_stem: str) -> str:
    s = (raw_font_name or file_stem).strip()
    prev = None
    while prev != s:
        prev = s
        s = _TRAILING_STYLE_RE.sub("", s).strip(" -_,")
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s or (raw_font_name or file_stem)


def font_supports_text(font: fitz.Font, text: str) -> bool:
    """Verify every visible character in `text` exists in `font` so no missing-glyph boxes appear."""
    if not text:
        return True
    checked: set[int] = set()
    for ch in text:
        cp = ord(ch)
        if cp < 32 or cp in checked:
            continue
        checked.add(cp)
        if not font.has_glyph(cp):
            return False
    return True


@dataclass(frozen=True)
class FontVariant:
    family: str
    full_name: str
    path: str
    bold: bool
    italic: bool
    serif: bool
    mono: bool
    turkish: bool
    weight_penalty: int


class SystemFontRegistry:
    """Thread-safe lazy cache of all usable TrueType/OpenType system fonts installed on Windows."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaded = False
        self._families: dict[str, list[FontVariant]] = {}
        self._norm_to_family: dict[str, str] = {}
        self._font_obj_cache: dict[str, fitz.Font] = {}

    def _collect_font_paths(self) -> list[Path]:
        paths: dict[str, Path] = {}
        win_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        user_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"

        if os.name == "nt":
            try:
                import winreg

                for hive, base_dir in ((winreg.HKEY_LOCAL_MACHINE, win_dir), (winreg.HKEY_CURRENT_USER, user_dir)):
                    try:
                        with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as k:
                            count = winreg.QueryInfoKey(k)[1]
                            for i in range(count):
                                _, val, _ = winreg.EnumValue(k, i)
                                p = Path(val) if Path(val).is_absolute() else (base_dir / val)
                                if p.suffix.lower() in (".ttf", ".otf", ".ttc") and p.is_file():
                                    paths[str(p).lower()] = p
                    except OSError:
                        pass
            except Exception:
                pass

        for directory in (win_dir, user_dir):
            if directory.is_dir():
                for ext in ("*.ttf", "*.otf", "*.ttc"):
                    for p in directory.glob(ext):
                        paths.setdefault(str(p).lower(), p)
        return sorted(paths.values(), key=lambda x: x.name.lower())

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            families: dict[str, list[FontVariant]] = {}
            for p in self._collect_font_paths():
                try:
                    f = fitz.Font(fontfile=str(p))
                    if not f.is_writable:
                        continue
                    if not all(f.has_glyph(ord(c)) for c in _LATIN_PROBE):
                        continue
                    raw_name = (f.name or p.stem).strip()
                    low = raw_name.lower()
                    if any(bad in low for bad in _EXCLUDED_FONT_TOKENS):
                        continue
                    fam = _normalize_system_family(raw_name, p.stem)
                    has_tr = all(f.has_glyph(ord(c)) for c in _TR_CHARS)
                    penalty = 0
                    if _WEIGHT_PENALTY_RE.search(raw_name):
                        penalty += 3
                    elif "medium" in low or "semibold" in low or "demibold" in low:
                        penalty += 1
                    variant = FontVariant(
                        family=fam,
                        full_name=raw_name,
                        path=str(p),
                        bold=bool(f.is_bold) or ("bold" in low and "semibold" not in low),
                        italic=bool(f.is_italic) or ("italic" in low) or ("oblique" in low),
                        serif=bool(f.is_serif) or any(k in low for k in ("times", "georgia", "cambria", "garamond", "palatino", "antiqua", "bookman", "constantia", "century")),
                        mono=bool(f.is_monospaced) or any(k in low for k in ("consola", "courier", "mono", "code", "lucida console")),
                        turkish=has_tr,
                        weight_penalty=penalty,
                    )
                    families.setdefault(fam, []).append(variant)
                except Exception:
                    continue

            self._families = families
            self._norm_to_family = {_norm_key(fam): fam for fam in families}
            self._loaded = True

    def _get_font_obj(self, path: str) -> Optional[fitz.Font]:
        with self._lock:
            obj = self._font_obj_cache.get(path)
            if obj is not None:
                return obj
        try:
            obj = fitz.Font(fontfile=path)
            with self._lock:
                self._font_obj_cache[path] = obj
            return obj
        except Exception:
            return None

    def list_families(self) -> list[dict[str, Any]]:
        """Return installed system font families with Turkish-support and style metadata."""
        self.ensure_loaded()
        pop_rank = {name.lower(): idx for idx, name in enumerate(_POPULAR_FAMILIES)}
        out: list[dict[str, Any]] = []
        for fam, variants in self._families.items():
            turkish = any(v.turkish for v in variants)
            serif = any(v.serif for v in variants)
            mono = any(v.mono for v in variants)
            has_bold = any(v.bold for v in variants)
            has_italic = any(v.italic for v in variants)
            out.append({
                "family": fam,
                "turkish": turkish,
                "serif": serif,
                "mono": mono,
                "has_bold": has_bold,
                "has_italic": has_italic,
                "variants_count": len(variants),
                "popular": fam.lower() in pop_rank,
                "_rank": pop_rank.get(fam.lower(), 999),
            })
        out.sort(key=lambda x: (x["_rank"], not x["turkish"], x["family"].lower()))
        for item in out:
            item.pop("_rank", None)
        return out

    def find_family(self, query: str) -> Optional[str]:
        """Resolve an exact, aliased, or fuzzy-matched installed system font family."""
        self.ensure_loaded()
        if not query:
            return None
        cleaned = clean_pdf_font_name(query)
        candidates = [query.strip(), cleaned]
        for cand in candidates:
            nk = _norm_key(cand)
            if not nk:
                continue
            # 1. Direct normalized match
            if nk in self._norm_to_family:
                return self._norm_to_family[nk]
            # 2. Alias table match
            alias = _PDF_FONT_ALIASES.get(nk)
            if alias and _norm_key(alias) in self._norm_to_family:
                return self._norm_to_family[_norm_key(alias)]
            # 3. Prefix alias match (e.g. "cmbx12" -> "cmbx" -> "Times New Roman")
            nk_alpha = re.sub(r"\d+$", "", nk)
            alias2 = _PDF_FONT_ALIASES.get(nk_alpha)
            if alias2 and _norm_key(alias2) in self._norm_to_family:
                return self._norm_to_family[_norm_key(alias2)]

        # 4. Safe prefix/substring family match (prefer longest matching installed family name)
        nk_clean = _norm_key(cleaned or query)
        if len(nk_clean) >= 4:
            best_fam: Optional[str] = None
            best_len = 0
            for norm_fam, fam in self._norm_to_family.items():
                if len(norm_fam) >= 4 and (nk_clean.startswith(norm_fam) or norm_fam.startswith(nk_clean)):
                    if len(norm_fam) > best_len:
                        best_fam = fam
                        best_len = len(norm_fam)
            if best_fam:
                return best_fam
        return None

    def pick_variant(
        self,
        family: str,
        *,
        bold: bool = False,
        italic: bool = False,
        text: str = "",
    ) -> Optional[FontVariant]:
        """Select the closest weight/italic variant inside `family` that supports all characters in `text`."""
        self.ensure_loaded()
        variants = self._families.get(family)
        if not variants:
            matched = self.find_family(family)
            if matched:
                variants = self._families.get(matched)
        if not variants:
            return None

        def score(v: FontVariant) -> tuple[int, int, int, int]:
            style_diff = (0 if v.bold == bold else 2) + (0 if v.italic == italic else 2)
            tr_pen = 0 if v.turkish else 1
            return (style_diff, v.weight_penalty, tr_pen, len(v.full_name))

        ranked = sorted(variants, key=score)
        if not text:
            return ranked[0]
        for v in ranked:
            fobj = self._get_font_obj(v.path)
            if fobj and font_supports_text(fobj, text):
                return v
        return None

    def pick_fallback(
        self,
        *,
        bold: bool = False,
        italic: bool = False,
        serif: bool = False,
        mono: bool = False,
        text: str = "",
    ) -> Optional[FontVariant]:
        """Pick the best Turkish-capable Unicode system font matching serif/mono/sans + bold/italic."""
        self.ensure_loaded()
        if mono:
            prefs = ["Consolas", "Courier New", "Lucida Console"]
        elif serif:
            prefs = ["Times New Roman", "Georgia", "Cambria", "Palatino Linotype", "Book Antiqua", "Garamond"]
        else:
            prefs = ["Segoe UI", "Arial", "Calibri", "Tahoma", "Verdana", "Trebuchet MS"]
        for fam in prefs:
            v = self.pick_variant(fam, bold=bold, italic=italic, text=text)
            if v:
                return v
        # Last resort: any Turkish-supporting font on the system
        for fam, variants in self._families.items():
            v = self.pick_variant(fam, bold=bold, italic=italic, text=text)
            if v:
                return v
        return None


_REGISTRY = SystemFontRegistry()


def get_font_registry() -> SystemFontRegistry:
    return _REGISTRY


def _try_extract_embedded_font(
    page: fitz.Page,
    pdf_font_name: str,
    text: str,
) -> Optional[tuple[bytes, str]]:
    """Tier 1: Extract the exact font binary embedded in the PDF if it supports every char of `text`."""
    if not pdf_font_name:
        return None
    doc = page.parent
    if doc is None:
        return None
    raw_low = pdf_font_name.strip().lower()
    clean_low = clean_pdf_font_name(pdf_font_name).lower()
    try:
        page_fonts = page.get_fonts(full=True) or []
    except Exception:
        return None

    for pf in page_fonts:
        xref = int(pf[0])
        basefont = str(pf[3] or "")
        bf_low = basefont.lower()
        bf_clean = clean_pdf_font_name(basefont).lower()
        if not (bf_low == raw_low or bf_low.endswith("+" + raw_low) or (clean_low and bf_clean == clean_low)):
            continue
        try:
            _bname, fext, _fsub, fbuf = doc.extract_font(xref)
            if not fbuf or fext in ("n/a", ""):
                continue
            ef = fitz.Font(fontbuffer=fbuf)
            if not ef.is_writable:
                continue
            if font_supports_text(ef, text):
                return (fbuf, clean_pdf_font_name(basefont) or basefont)
        except Exception:
            continue
    return None


def inspect_line_font(
    page: fitz.Page,
    pdf_font_name: str,
    *,
    bold: bool = False,
    italic: bool = False,
    serif: bool = False,
    mono: bool = False,
) -> dict[str, Any]:
    """Inspect a PDF text line's font and report how sscDocTool matches it (embedded / system / fallback)."""
    reg = get_font_registry()
    display = clean_pdf_font_name(pdf_font_name) or ("Monospace" if mono else ("Serif" if serif else "Sans"))

    # Check if embedded font exists & is reusable
    embedded = _try_extract_embedded_font(page, pdf_font_name, "Aa")
    sys_fam = reg.find_family(pdf_font_name)
    if embedded and sys_fam:
        return {
            "font_display": display,
            "matched_family": sys_fam,
            "match_source": "embedded",
            "match_label": f"{display} (Gömülü + Sistem)",
        }
    if embedded:
        return {
            "font_display": display,
            "matched_family": embedded[1],
            "match_source": "embedded",
            "match_label": f"{embedded[1]} (Gömülü PDF Fontu)",
        }
    if sys_fam:
        return {
            "font_display": display,
            "matched_family": sys_fam,
            "match_source": "system_match",
            "match_label": f"{sys_fam} (Sistem Eşleşmesi)",
        }
    fb = reg.pick_fallback(bold=bold, italic=italic, serif=serif, mono=mono)
    fb_name = fb.family if fb else "Segoe UI"
    return {
        "font_display": display,
        "matched_family": fb_name,
        "match_source": "fallback",
        "match_label": f"{display} → {fb_name}",
    }


def resolve_font_for_page(
    page: fitz.Page,
    text: str,
    *,
    requested_family: Optional[str] = None,
    pdf_font_name: str = "",
    bold: bool = False,
    italic: bool = False,
    serif: bool = False,
    mono: bool = False,
    style_changed: bool = False,
) -> dict[str, Any]:
    """Resolve the exact font (Tier 1 embedded -> Tier 2 exact system match -> Tier 3 Turkish Unicode fallback).

    Returns dict with keys: fontname, fontfile (optional), fontbuffer (optional), matched_name, source.
    """
    reg = get_font_registry()
    req = (requested_family or "").strip()

    # Explicit family chosen by user (not empty and not "auto")
    if req and req.lower() != "auto":
        # Legacy UI shortcuts compatibility
        if req.lower() == "serif":
            v = reg.pick_fallback(bold=bold, italic=italic, serif=True, mono=False, text=text)
        elif req.lower() == "mono":
            v = reg.pick_fallback(bold=bold, italic=italic, serif=False, mono=True, text=text)
        elif req.lower() == "sans":
            v = reg.pick_fallback(bold=bold, italic=italic, serif=False, mono=False, text=text)
        else:
            v = reg.pick_variant(req, bold=bold, italic=italic, text=text)
            if v is None:
                v = reg.pick_fallback(bold=bold, italic=italic, serif=serif, mono=mono, text=text)
        if v:
            key = "f_" + hashlib.sha1(v.path.lower().encode("utf-8")).hexdigest()[:10]
            return {"fontname": key, "fontfile": v.path, "fontbuffer": None, "matched_name": v.family, "source": "user_selected"}

    # Auto mode — Tier 1: Exact embedded PDF font (when bold/italic wasn't changed away from original span)
    if pdf_font_name and not style_changed:
        emb = _try_extract_embedded_font(page, pdf_font_name, text)
        if emb is not None:
            buf, disp = emb
            key = "e_" + hashlib.sha1(buf[:4096] + str(len(buf)).encode("ascii")).hexdigest()[:10]
            return {"fontname": key, "fontfile": None, "fontbuffer": buf, "matched_name": disp, "source": "embedded"}

    # Auto mode — Tier 2: Exact or aliased installed Windows system font with requested Bold/Italic
    if pdf_font_name:
        sys_fam = reg.find_family(pdf_font_name)
        if sys_fam:
            v = reg.pick_variant(sys_fam, bold=bold, italic=italic, text=text)
            if v:
                key = "f_" + hashlib.sha1(v.path.lower().encode("utf-8")).hexdigest()[:10]
                return {"fontname": key, "fontfile": v.path, "fontbuffer": None, "matched_name": v.family, "source": "system_match"}

    # Tier 3: Closest Turkish-capable Unicode system font preserving Serif / Mono / Sans + Bold / Italic
    fb = reg.pick_fallback(bold=bold, italic=italic, serif=serif, mono=mono, text=text)
    if fb:
        key = "f_" + hashlib.sha1(fb.path.lower().encode("utf-8")).hexdigest()[:10]
        return {"fontname": key, "fontfile": fb.path, "fontbuffer": None, "matched_name": fb.family, "source": "fallback"}

    return {"fontname": "helv", "fontfile": None, "fontbuffer": None, "matched_name": "Helvetica", "source": "builtin"}


def list_document_fonts(doc: fitz.Document) -> list[dict[str, Any]]:
    """Summarize all fonts detected across an open PDF document and their match status."""
    reg = get_font_registry()
    seen: dict[str, dict[str, Any]] = {}
    for pno in range(min(len(doc), 100)):
        try:
            pfonts = doc[pno].get_fonts(full=True) or []
        except Exception:
            continue
        for pf in pfonts:
            xref = int(pf[0])
            ext = str(pf[1] or "")
            ftype = str(pf[2] or "")
            basefont = str(pf[3] or "")
            if not basefont:
                continue
            display = clean_pdf_font_name(basefont) or basefont
            key = display.lower()
            if key in seen:
                continue
            sys_match = reg.find_family(basefont)
            embedded = ext not in ("", "n/a")
            seen[key] = {
                "raw_name": basefont,
                "display_name": display,
                "type": ftype,
                "embedded": embedded,
                "system_match": sys_match,
                "xref": xref,
            }
    return sorted(seen.values(), key=lambda x: x["display_name"].lower())
