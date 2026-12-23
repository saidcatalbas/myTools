"""End-to-end tests for FileCraft core engines, FastAPI endpoints, and CLI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from typer.testing import CliRunner

from filecraft.archive_ops import (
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
from filecraft.cli import app as cli_app
from filecraft.data_ops import convert_data_file
from filecraft.image_ops import generate_favicon_pack, image_collage, image_info, image_process
from filecraft.media_ops import extract_or_convert_audio, media_probe, media_trim, video_convert_compress, video_to_gif
from filecraft.ocr_ops import run_ocr
from filecraft.pdf_ops import (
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
from filecraft.recipes import run_recipe
from filecraft.web import create_app
from mytools_common.paths import find_ffmpeg


def _make_sample_pdf(path: Path, pages: int = 2, prefix: str = "Merhaba") -> Path:
    doc = fitz.open()
    for i in range(pages):
        p = doc.new_page()
        p.insert_text((72, 72), f"{prefix} Sayfa {i + 1} - FileCraft Test Belgesi", fontsize=14)
    doc.set_metadata({"author": "TestAuthor", "title": "TestDoc"})
    doc.save(path)
    doc.close()
    return path


def _make_sample_image(path: Path, size: tuple[int, int] = (320, 200), color: tuple[int, int, int] = (40, 120, 220)) -> Path:
    im = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(im)
    draw.rectangle([20, 20, size[0] - 20, size[1] - 20], outline=(255, 255, 255), width=4)
    im.save(path)
    return path


def test_pdf_full_pipeline(tmp_path: Path) -> None:
    p1 = _make_sample_pdf(tmp_path / "a.pdf", pages=2, prefix="Birinci")
    p2 = _make_sample_pdf(tmp_path / "b.pdf", pages=2, prefix="Ikinci")

    merged = tmp_path / "merged.pdf"
    res_m = pdf_merge([p1, p2], merged)
    assert res_m["total_pages"] == 4
    assert pdf_info(merged)["pages"] == 4

    split_dir = tmp_path / "split"
    res_s = pdf_split(merged, split_dir, ranges="1-2,4")
    assert res_s["count"] == 1
    assert pdf_info(res_s["outputs"][0])["pages"] == 3

    mod = tmp_path / "mod.pdf"
    res_mod = pdf_modify_pages(merged, mod, rotate_angle=90, rotate_pages="1", delete_pages="4")
    assert res_mod["pages"] == 3

    comp = tmp_path / "comp.pdf"
    res_c = pdf_compress(merged, comp, level="balanced")
    assert Path(res_c["output"]).is_file()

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

    txt_res = pdf_extract_text(merged, as_markdown=True)
    assert "Birinci Sayfa 1" in txt_res["text"]

    img_out = pdf_to_images(p1, tmp_path / "imgs", fmt="png", dpi=72)
    assert img_out["count"] == 2
    back_pdf = tmp_path / "back.pdf"
    assert images_to_pdf(img_out["outputs"], back_pdf)["pages"] == 2


def test_image_operations_and_recipes(tmp_path: Path) -> None:
    i1 = _make_sample_image(tmp_path / "photo1.png", (400, 300), (20, 80, 180))
    i2 = _make_sample_image(tmp_path / "photo2.png", (400, 300), (180, 80, 20))

    info = image_info(i1)
    assert info["width"] == 400 and info["height"] == 300

    out_webp = tmp_path / "out.webp"
    res = image_process(i1, out_webp, target_format="webp", width=200, quality=80, watermark_text="myTools", strip_exif=True)
    assert res["width"] == 200 and out_webp.is_file()

    col = tmp_path / "collage.png"
    res_c = image_collage([i1, i2], col, direction="horizontal")
    assert res_c["width"] > 400

    fav_res = generate_favicon_pack(i1, tmp_path / "fav")
    assert fav_res["count"] == 6

    rcp_res = run_recipe("web-images", [i1, i2], tmp_path / "rcp_out", max_width=250)
    assert rcp_res["count"] == 2


def test_data_archive_folder_security(tmp_path: Path) -> None:
    # Data conversions
    csv_p = tmp_path / "data.csv"
    csv_p.write_text("ad,yas,sehir\nSaid,28,Istanbul\nAli,31,Ankara\n", encoding="utf-8")
    xlsx_p = tmp_path / "data.xlsx"
    json_p = tmp_path / "data.json"
    md_p = tmp_path / "data.md"
    assert convert_data_file(csv_p, xlsx_p)["rows"] == 2
    assert convert_data_file(xlsx_p, json_p)["rows"] == 2
    assert json.loads(json_p.read_text(encoding="utf-8"))[0]["ad"] == "Said"
    convert_data_file(json_p, md_p)
    assert "| ad | yas | sehir |" in md_p.read_text(encoding="utf-8")

    html_p = tmp_path / "doc.html"
    convert_data_file(md_p, html_p)
    assert "<table" in html_p.read_text(encoding="utf-8")

    # Archives (ZIP & 7Z)
    for ext in ("zip", "tar.gz", "7z"):
        arc = tmp_path / f"bundle.{ext}"
        assert archive_create([csv_p, json_p], arc)["files_added"] == 2
        assert archive_list(arc)["count"] >= 2
        ext_dir = tmp_path / f"ext_{ext.replace('.', '_')}"
        archive_extract(arc, ext_dir)
        assert (ext_dir / "data.csv").is_file()

    # Folder rename, duplicates, organize
    fdir = tmp_path / "messy"
    fdir.mkdir()
    (fdir / "Report 1.txt").write_text("same-content", encoding="utf-8")
    (fdir / "Report 2.txt").write_text("same-content", encoding="utf-8")
    (fdir / "unique.json").write_text("{}", encoding="utf-8")

    dups = find_duplicates(fdir)
    assert dups["duplicate_groups"] == 1 and dups["duplicate_files"] == 1
    del_res = delete_duplicate_files(dups["groups"][0]["duplicates"])
    assert del_res["deleted_count"] == 1

    ren_preview = bulk_rename(fdir, prefix="2026_", find=" ", replace="_", dry_run=True)
    assert ren_preview["count"] >= 1
    ren_applied = bulk_rename(fdir, prefix="2026_", find=" ", replace="_", dry_run=False)
    assert ren_applied["applied"] >= 1

    org = organize_folder(fdir, mode="category", dry_run=False)
    assert org["moved"] >= 2

    # Hash, AES-256 encrypt/decrypt, Diff
    h = compute_hashes(csv_p)
    assert compute_hashes(csv_p, expected=h["hashes"]["sha256"])["verified"] is True

    enc_f = tmp_path / "secret.fcenc"
    dec_f = tmp_path / "secret_dec.csv"
    encrypt_file(csv_p, enc_f, "guclu-parola")
    decrypt_file(enc_f, dec_f, "guclu-parola")
    assert dec_f.read_bytes() == csv_p.read_bytes()

    f1 = tmp_path / "v1.txt"
    f2 = tmp_path / "v2.txt"
    f1.write_text("satir 1\nsatir 2\n", encoding="utf-8")
    f2.write_text("satir 1\nsatir 2 degisti\nsatir 3\n", encoding="utf-8")
    d = diff_text_files(f1, f2)
    assert not d["identical"] and d["added_lines"] >= 2


def test_media_with_ffmpeg(tmp_path: Path) -> None:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return
    # Generate a tiny 1-second test video + audio with FFmpeg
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
    assert small_vid.is_file()

    trimmed = tmp_path / "trim.mp4"
    media_trim(vid, trimmed, start="0", duration="0.5")
    assert trimmed.is_file()

    gif = tmp_path / "out.gif"
    video_to_gif(vid, gif, fps=6, width=160)
    assert gif.is_file() and gif.stat().st_size > 100


def test_filecraft_cli_and_web(tmp_path: Path) -> None:
    runner = CliRunner()
    res = runner.invoke(cli_app, ["--version"])
    assert res.exit_code == 0 and "FileCraft" in res.output

    p1 = _make_sample_pdf(tmp_path / "cli1.pdf", pages=1)
    p2 = _make_sample_pdf(tmp_path / "cli2.pdf", pages=1)
    out = tmp_path / "cli_merged.pdf"
    res2 = runner.invoke(cli_app, ["pdf", "merge", str(p1), str(p2), "-o", str(out), "--json"])
    assert res2.exit_code == 0 and json.loads(res2.output)["total_pages"] == 2

    client = TestClient(create_app())
    assert client.get("/api/health").status_code == 200
    assert "FileCraft" in client.get("/").text


def test_offline_ocr_on_generated_image(tmp_path: Path) -> None:
    img_path = tmp_path / "ocr_sample.png"
    im = Image.new("RGB", (600, 140), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except Exception:
        font = ImageFont.load_default()
    draw.text((30, 45), "FILECRAFT OCR 2026", fill=(0, 0, 0), font=font)
    im.save(img_path)

    res = run_ocr(img_path)
    assert "FILECRAFT" in res["text"].upper() or "2026" in res["text"]
