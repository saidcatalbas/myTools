"""Web Clipper, Document/Folder Importer, and Obsidian-compatible Markdown/JSON Exporter."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import docx
import pymupdf as fitz
import httpx
from bs4 import BeautifulSoup

from mytools_common.text_utils import safe_filename

from .store import VaultStore

SUPPORTED_TEXT_EXTS = {
    ".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml",
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".sql", ".sh", ".ps1",
}


def clip_url(
    store: VaultStore,
    url: str,
    *,
    collection: str = "Web Arşivi",
    tags: Optional[list[str]] = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Fetch a web page, extract clean article text & metadata, and archive locally."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
    }
    with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        html = resp.text

    soup = BeautifulSoup(html, "lxml")
    for bad in soup(["script", "style", "noscript", "svg", "nav", "footer", "aside", "iframe", "form"]):
        bad.decompose()

    title = ""
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        title = str(og_title["content"]).strip()
    elif soup.title and soup.title.string:
        title = soup.title.string.strip()
    if not title:
        title = urlparse(url).netloc or url

    desc = ""
    meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", property="og:description")
    if meta_desc and meta_desc.get("content"):
        desc = str(meta_desc["content"]).strip()

    # Prefer <article> or <main>
    container = soup.find("article") or soup.find("main") or soup.body or soup
    paragraphs: list[str] = []
    for el in container.find_all(["h1", "h2", "h3", "p", "li", "pre", "blockquote"]):
        txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
        if not txt or len(txt) < 3:
            continue
        if el.name == "h1":
            paragraphs.append(f"# {txt}")
        elif el.name == "h2":
            paragraphs.append(f"## {txt}")
        elif el.name == "h3":
            paragraphs.append(f"### {txt}")
        elif el.name == "li":
            paragraphs.append(f"- {txt}")
        elif el.name == "blockquote":
            paragraphs.append(f"> {txt}")
        elif el.name == "pre":
            paragraphs.append(f"```\n{el.get_text()}\n```")
        else:
            paragraphs.append(txt)

    body = "\n\n".join(paragraphs).strip()
    if not body:
        body = re.sub(r"\n{3,}", "\n\n", container.get_text("\n", strip=True))
    domain = urlparse(url).netloc.replace("www.", "")
    auto_tags = list(tags or []) + ["web", domain.split(".")[0]]
    header = f"> Kaynak: [{url}]({url})\n\n"
    return store.create_item(
        title=title[:180],
        content=header + body[:120_000],
        summary=desc[:400] or body[:240],
        item_type="bookmark",
        collection=collection,
        tags=auto_tags,
        source_url=url,
        metadata={"domain": domain, "char_count": len(body)},
    )


def _extract_file_text(path: Path) -> tuple[str, str, str]:
    """Return (item_type, language, text_content) from a local file."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        parts = []
        with fitz.open(path) as doc:
            for idx, page in enumerate(doc):
                t = page.get_text("text").strip()
                if t:
                    parts.append(f"## Sayfa {idx + 1}\n\n{t}")
        return "document", "", "\n\n".join(parts)
    if ext == ".docx":
        d = docx.Document(str(path))
        text = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
        return "document", "", text
    if ext in (".md", ".markdown", ".txt"):
        return "note", "", path.read_text(encoding="utf-8", errors="replace")
    if ext in SUPPORTED_TEXT_EXTS:
        lang = ext.lstrip(".")
        raw = path.read_text(encoding="utf-8", errors="replace")
        return "snippet", lang, raw
    raise ValueError(f"İçe aktarma için desteklenmeyen dosya türü: {ext}")


def import_file(
    store: VaultStore,
    path: str | Path,
    *,
    collection: str = "Belgeler",
    tags: Optional[list[str]] = None,
) -> dict[str, Any]:
    p = Path(path)
    item_type, lang, text = _extract_file_text(p)
    ext_tag = p.suffix.lstrip(".").lower()
    merged_tags = list(tags or []) + ([ext_tag] if ext_tag else [])
    summary = re.sub(r"\s+", " ", text)[:260].strip()
    return store.create_item(
        title=p.stem,
        content=text[:250_000],
        summary=summary,
        item_type=item_type,
        collection=collection,
        tags=merged_tags,
        source_path=str(p.resolve()),
        language=lang,
        metadata={"filename": p.name, "size_bytes": p.stat().st_size},
    )


def import_folder(
    store: VaultStore,
    folder: str | Path,
    *,
    collection: Optional[str] = None,
    tags: Optional[list[str]] = None,
    recursive: bool = True,
) -> dict[str, Any]:
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"Klasör bulunamadı: {root}")
    allowed = SUPPORTED_TEXT_EXTS | {".pdf", ".docx"}
    iterator = root.rglob("*") if recursive else root.iterdir()
    imported = []
    skipped = []
    col_name = collection or root.name
    for p in sorted(iterator):
        if not p.is_file() or p.suffix.lower() not in allowed:
            continue
        try:
            item = import_file(store, p, collection=col_name, tags=tags)
            imported.append({"id": item["id"], "title": item["title"], "file": str(p)})
        except Exception as exc:
            skipped.append({"file": str(p), "error": str(exc)})
    return {"imported_count": len(imported), "skipped_count": len(skipped), "imported": imported, "skipped": skipped}


def import_browser_bookmarks_html(
    store: VaultStore,
    html_path: str | Path,
    *,
    collection: str = "Yer İmleri",
) -> dict[str, Any]:
    """Import Chrome/Edge/Firefox exported bookmarks HTML file."""
    p = Path(html_path)
    soup = BeautifulSoup(p.read_text(encoding="utf-8", errors="replace"), "lxml")
    count = 0
    for a in soup.find_all("a"):
        href = a.get("href")
        if not href or not str(href).startswith(("http://", "https://")):
            continue
        title = a.get_text(strip=True) or str(href)
        domain = urlparse(str(href)).netloc.replace("www.", "")
        store.create_item(
            title=title[:180],
            content=f"Kaynak: [{title}]({href})",
            item_type="bookmark",
            collection=collection,
            tags=["bookmark", domain.split(".")[0]] if domain else ["bookmark"],
            source_url=str(href),
        )
        count += 1
    return {"imported_bookmarks": count}


def export_vault_markdown(store: VaultStore, output_dir: str | Path) -> dict[str, Any]:
    """Export all active items to Obsidian-compatible Markdown files with YAML frontmatter."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    items = store.list_items(limit=100_000)
    written = 0
    for item in items:
        col_dir = out / safe_filename(item["collection"], default="Genel")
        col_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{item['id']:04d}_{safe_filename(item['title'])}.md"
        fm_lines = [
            "---",
            f"id: {item['id']}",
            f"title: {json.dumps(item['title'], ensure_ascii=False)}",
            f"type: {item['item_type']}",
            f"collection: {json.dumps(item['collection'], ensure_ascii=False)}",
            f"tags: {json.dumps(item['tags'], ensure_ascii=False)}",
            f"created_at: {item['created_at']}",
            f"updated_at: {item['updated_at']}",
        ]
        if item.get("source_url"):
            fm_lines.append(f"source_url: {json.dumps(item['source_url'], ensure_ascii=False)}")
        fm_lines.append("---\n")
        body = f"# {item['title']}\n\n{item['content']}\n"
        (col_dir / fname).write_text("\n".join(fm_lines) + "\n" + body, encoding="utf-8")
        written += 1
    return {"output_dir": str(out), "exported_count": written}


def export_vault_json(store: VaultStore, output_path: str | Path) -> dict[str, Any]:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    items = store.list_items(limit=100_000)
    out.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"output": str(out), "exported_count": len(items)}
