"""Archive, Bulk Rename, Duplicate Finder, Folder Organizer, Hashing, Encryption, and Diff."""

from __future__ import annotations

import base64
import datetime
import difflib
import hashlib
import os
import re
import shutil
import tarfile
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

import py7zr
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

_ENCRYPT_MAGIC = b"FCENC1"

FILE_CATEGORIES: dict[str, set[str]] = {
    "Belgeler": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"},
    "Gorseller": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico", ".heic", ".heif", ".tiff", ".avif"},
    "Videolar": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v"},
    "Sesler": {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma", ".opus"},
    "Arsivler": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
    "Kod_ve_Veri": {".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".json", ".yaml", ".yml", ".toml", ".xml", ".sql", ".sh", ".ps1"},
    "Kurulumlar": {".exe", ".msi", ".msix", ".bat", ".apk", ".dmg", ".iso"},
}


# ---------------------------------------------------------------------------
# Archives (ZIP / TAR.GZ / 7Z)
# ---------------------------------------------------------------------------
def archive_create(inputs: list[str | Path], output_path: str | Path, fmt: Optional[str] = None) -> dict[str, Any]:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    archive_fmt = (fmt or "".join(out.suffixes[-2:]).lstrip(".") if out.name.endswith(".tar.gz") else out.suffix.lstrip(".")).lower()
    if archive_fmt in ("tgz", "tar.gz"):
        archive_fmt = "tar.gz"

    files_added = 0
    if archive_fmt == "zip":
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for item in inputs:
                p = Path(item)
                if p.is_dir():
                    for sub in p.rglob("*"):
                        if sub.is_file():
                            zf.write(sub, arcname=str(Path(p.name) / sub.relative_to(p)))
                            files_added += 1
                elif p.is_file():
                    zf.write(p, arcname=p.name)
                    files_added += 1
    elif archive_fmt == "tar.gz":
        with tarfile.open(out, "w:gz") as tf:
            for item in inputs:
                p = Path(item)
                tf.add(p, arcname=p.name)
                files_added += sum(1 for s in p.rglob("*") if s.is_file()) if p.is_dir() else 1
    elif archive_fmt == "7z":
        with py7zr.SevenZipFile(out, "w") as sz:
            for item in inputs:
                p = Path(item)
                if p.is_dir():
                    sz.writeall(p, arcname=p.name)
                    files_added += sum(1 for s in p.rglob("*") if s.is_file())
                elif p.is_file():
                    sz.write(p, arcname=p.name)
                    files_added += 1
    else:
        raise ValueError(f"Desteklenmeyen arşiv formatı: {archive_fmt}")

    return {"output": str(out), "format": archive_fmt, "files_added": files_added, "size_bytes": out.stat().st_size}


def archive_list(archive_path: str | Path) -> dict[str, Any]:
    p = Path(archive_path)
    entries: list[dict[str, Any]] = []
    name_low = p.name.lower()
    if name_low.endswith(".zip"):
        with zipfile.ZipFile(p, "r") as zf:
            for info in zf.infolist():
                entries.append({"name": info.filename, "size": info.file_size, "compressed": info.compress_size})
    elif name_low.endswith((".tar.gz", ".tgz", ".tar", ".tar.bz2", ".tar.xz")):
        with tarfile.open(p, "r:*") as tf:
            for m in tf.getmembers():
                entries.append({"name": m.name, "size": m.size, "is_dir": m.isdir()})
    elif name_low.endswith(".7z"):
        with py7zr.SevenZipFile(p, "r") as sz:
            for info in sz.list():
                entries.append({"name": info.filename, "size": info.uncompressed, "is_dir": info.is_directory})
    else:
        raise ValueError(f"Desteklenmeyen arşiv dosyası: {p.name}")
    return {"archive": str(p), "count": len(entries), "entries": entries}


def archive_extract(archive_path: str | Path, output_dir: str | Path, password: Optional[str] = None) -> dict[str, Any]:
    p = Path(archive_path)
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    name_low = p.name.lower()

    def _check_safe(target: Path) -> None:
        if not str(target.resolve()).startswith(str(out_dir)):
            raise ValueError(f"Güvenlik uyarısı (Path Traversal): {target}")

    extracted = 0
    if name_low.endswith(".zip"):
        with zipfile.ZipFile(p, "r") as zf:
            for info in zf.infolist():
                _check_safe(out_dir / info.filename)
            zf.extractall(out_dir, pwd=password.encode("utf-8") if password else None)
            extracted = len(zf.infolist())
    elif name_low.endswith((".tar.gz", ".tgz", ".tar", ".tar.bz2", ".tar.xz")):
        with tarfile.open(p, "r:*") as tf:
            members = tf.getmembers()
            for m in members:
                _check_safe(out_dir / m.name)
            tf.extractall(out_dir, filter="data")
            extracted = len(members)
    elif name_low.endswith(".7z"):
        with py7zr.SevenZipFile(p, "r", password=password) as sz:
            extracted = len(sz.getnames())
            sz.extractall(path=out_dir)
    else:
        raise ValueError(f"Desteklenmeyen arşiv formatı: {p.name}")

    return {"output_dir": str(out_dir), "extracted_count": extracted}


# ---------------------------------------------------------------------------
# Bulk Rename (with dry-run preview)
# ---------------------------------------------------------------------------
def bulk_rename(
    folder: str | Path,
    *,
    prefix: str = "",
    suffix: str = "",
    find: str = "",
    replace: str = "",
    use_regex: bool = False,
    lowercase: bool = False,
    add_numbering: bool = False,
    start_num: int = 1,
    add_date: bool = False,
    extension_filter: Optional[str] = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"Klasör bulunamadı: {root}")
    ext_allow = None
    if extension_filter:
        ext_allow = {("." + e.strip().lstrip(".").lower()) for e in extension_filter.split(",") if e.strip()}

    files = sorted(p for p in root.iterdir() if p.is_file())
    if ext_allow:
        files = [p for p in files if p.suffix.lower() in ext_allow]

    plan: list[dict[str, str]] = []
    seen_targets: set[str] = set()
    num = start_num
    today = datetime.date.today().strftime("%Y%m%d")

    for f in files:
        stem = f.stem
        ext = f.suffix
        if find:
            if use_regex:
                stem = re.sub(find, replace, stem)
            else:
                stem = stem.replace(find, replace)
        if lowercase:
            stem = stem.lower()
            ext = ext.lower()
        parts = []
        if add_date:
            parts.append(today)
        if prefix:
            parts.append(prefix)
        parts.append(stem)
        if suffix:
            parts.append(suffix)
        if add_numbering:
            parts.append(f"_{num:03d}")
            num += 1
        new_name = "".join(parts) + ext
        target = f.with_name(new_name)
        if new_name != f.name:
            key = new_name.lower()
            if key in seen_targets:
                target = f.with_name(f"{Path(new_name).stem}_{num}{ext}")
                new_name = target.name
                num += 1
            seen_targets.add(new_name.lower())
            plan.append({"old_name": f.name, "new_name": new_name, "old_path": str(f), "new_path": str(target)})

    applied = 0
    if not dry_run:
        # Two-phase rename via temporary names to avoid case/swap collisions
        temps: list[tuple[Path, Path]] = []
        for idx, item in enumerate(plan):
            src = Path(item["old_path"])
            tmp = src.with_name(f".__fc_tmp_{idx}_{src.name}")
            src.rename(tmp)
            temps.append((tmp, Path(item["new_path"])))
        for tmp, dst in temps:
            tmp.rename(dst)
            applied += 1

    return {"folder": str(root), "dry_run": dry_run, "changes": plan, "count": len(plan), "applied": applied}


# ---------------------------------------------------------------------------
# Duplicate Finder (SHA-256)
# ---------------------------------------------------------------------------
def _file_sha256(path: Path, max_bytes: Optional[int] = None) -> str:
    h = hashlib.sha256()
    read_total = 0
    with path.open("rb") as f:
        while True:
            chunk_size = 65536 if max_bytes is None else min(65536, max_bytes - read_total)
            if chunk_size <= 0:
                break
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
            read_total += len(chunk)
    return h.hexdigest()


def find_duplicates(
    folder: str | Path,
    *,
    recursive: bool = True,
    min_size_bytes: int = 1,
) -> dict[str, Any]:
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"Klasör bulunamadı: {root}")

    by_size: dict[int, list[Path]] = defaultdict(list)
    iterator = root.rglob("*") if recursive else root.iterdir()
    scanned = 0
    for p in iterator:
        if p.is_file():
            scanned += 1
            try:
                sz = p.stat().st_size
                if sz >= min_size_bytes:
                    by_size[sz].append(p)
            except OSError:
                continue

    # Fast partial hash pre-filter, then full SHA-256
    by_hash: dict[str, list[Path]] = defaultdict(list)
    for sz, paths in by_size.items():
        if len(paths) < 2:
            continue
        partial_map: dict[str, list[Path]] = defaultdict(list)
        for p in paths:
            try:
                partial_map[_file_sha256(p, max_bytes=8192)].append(p)
            except OSError:
                continue
        for p_paths in partial_map.values():
            if len(p_paths) < 2:
                continue
            for p in p_paths:
                try:
                    by_hash[_file_sha256(p)].append(p)
                except OSError:
                    continue

    groups: list[dict[str, Any]] = []
    reclaimable = 0
    for digest, paths in by_hash.items():
        if len(paths) < 2:
            continue
        paths_sorted = sorted(paths, key=lambda x: (x.stat().st_mtime, str(x)))
        sz = paths_sorted[0].stat().st_size
        reclaimable += sz * (len(paths_sorted) - 1)
        groups.append({
            "sha256": digest,
            "size_bytes": sz,
            "count": len(paths_sorted),
            "keep": str(paths_sorted[0]),
            "duplicates": [str(x) for x in paths_sorted[1:]],
            "all_files": [str(x) for x in paths_sorted],
        })

    groups.sort(key=lambda g: g["size_bytes"] * (g["count"] - 1), reverse=True)
    return {
        "folder": str(root),
        "scanned_files": scanned,
        "duplicate_groups": len(groups),
        "duplicate_files": sum(len(g["duplicates"]) for g in groups),
        "reclaimable_bytes": reclaimable,
        "groups": groups,
    }


def delete_duplicate_files(paths: list[str | Path]) -> dict[str, Any]:
    deleted: list[str] = []
    freed = 0
    for item in paths:
        p = Path(item)
        if p.is_file():
            sz = p.stat().st_size
            p.unlink()
            deleted.append(str(p))
            freed += sz
    return {"deleted_count": len(deleted), "freed_bytes": freed, "deleted": deleted}


# ---------------------------------------------------------------------------
# Smart Folder Organizer
# ---------------------------------------------------------------------------
def _classify_extension(ext: str) -> str:
    low = ext.lower()
    for cat, exts in FILE_CATEGORIES.items():
        if low in exts:
            return cat
    return "Diger"


def organize_folder(
    folder: str | Path,
    *,
    mode: str = "category",  # category | date | extension
    dry_run: bool = True,
) -> dict[str, Any]:
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"Klasör bulunamadı: {root}")

    moves: list[dict[str, str]] = []
    for p in sorted(root.iterdir()):
        if not p.is_file():
            continue
        if mode == "date":
            dt = datetime.datetime.fromtimestamp(p.stat().st_mtime)
            sub = dt.strftime("%Y-%m")
        elif mode == "extension":
            sub = p.suffix.lstrip(".").upper() or "UZANTISIZ"
        else:
            sub = _classify_extension(p.suffix)
        target_dir = root / sub
        target = target_dir / p.name
        if target.exists() and target != p:
            target = target_dir / f"{p.stem}_copy{p.suffix}"
        moves.append({"source": str(p), "destination": str(target), "group": sub, "filename": p.name})

    moved = 0
    if not dry_run:
        for item in moves:
            dst = Path(item["destination"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(item["source"], str(dst))
            moved += 1

    return {"folder": str(root), "mode": mode, "dry_run": dry_run, "count": len(moves), "moved": moved, "moves": moves}


# ---------------------------------------------------------------------------
# Hashing, AES-256-GCM File Encryption, and Text Diff
# ---------------------------------------------------------------------------
def compute_hashes(path: str | Path, expected: Optional[str] = None) -> dict[str, Any]:
    p = Path(path)
    algos = {"md5": hashlib.md5(), "sha1": hashlib.sha1(), "sha256": hashlib.sha256(), "sha512": hashlib.sha512()}
    with p.open("rb") as f:
        while chunk := f.read(65536):
            for h in algos.values():
                h.update(chunk)
    digests = {k: v.hexdigest() for k, v in algos.items()}
    matched: Optional[bool] = None
    if expected:
        exp = expected.strip().lower()
        matched = any(d.lower() == exp for d in digests.values())
    return {"file": str(p), "size_bytes": p.stat().st_size, "hashes": digests, "verified": matched}


def _derive_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=390_000)
    return kdf.derive(password.encode("utf-8"))


def encrypt_file(input_path: str | Path, output_path: str | Path, password: str) -> dict[str, Any]:
    if not password:
        raise ValueError("Şifreleme parolası boş olamaz.")
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _derive_key(password, salt)
    aes = AESGCM(key)
    plaintext = src.read_bytes()
    ciphertext = aes.encrypt(nonce, plaintext, _ENCRYPT_MAGIC)
    out.write_bytes(_ENCRYPT_MAGIC + salt + nonce + ciphertext)
    return {"output": str(out), "algorithm": "AES-256-GCM + PBKDF2-SHA256", "size_bytes": out.stat().st_size}


def decrypt_file(input_path: str | Path, output_path: str | Path, password: str) -> dict[str, Any]:
    if not password:
        raise ValueError("Şifre çözme parolası boş olamaz.")
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    blob = src.read_bytes()
    if not blob.startswith(_ENCRYPT_MAGIC) or len(blob) < len(_ENCRYPT_MAGIC) + 28:
        raise ValueError("Geçersiz sscDocTool şifreli dosyası.")
    offset = len(_ENCRYPT_MAGIC)
    salt = blob[offset:offset + 16]
    nonce = blob[offset + 16:offset + 28]
    ciphertext = blob[offset + 28:]
    key = _derive_key(password, salt)
    aes = AESGCM(key)
    try:
        plaintext = aes.decrypt(nonce, ciphertext, _ENCRYPT_MAGIC)
    except Exception as exc:
        raise ValueError("Parola hatalı veya dosya bozulmuş.") from exc
    out.write_bytes(plaintext)
    return {"output": str(out), "size_bytes": out.stat().st_size}


def diff_text_files(file_a: str | Path, file_b: str | Path) -> dict[str, Any]:
    pa, pb = Path(file_a), Path(file_b)
    lines_a = pa.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    lines_b = pb.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    diff_lines = list(difflib.unified_diff(lines_a, lines_b, fromfile=pa.name, tofile=pb.name, lineterm=""))
    added = sum(1 for l in diff_lines if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff_lines if l.startswith("-") and not l.startswith("---"))
    return {
        "file_a": str(pa),
        "file_b": str(pb),
        "identical": len(diff_lines) == 0,
        "added_lines": added,
        "removed_lines": removed,
        "diff": "\n".join(diff_lines),
    }


def base64_encode_file(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    encoded = base64.b64encode(p.read_bytes()).decode("ascii")
    return {"file": str(p), "size_bytes": p.stat().st_size, "base64": encoded}
