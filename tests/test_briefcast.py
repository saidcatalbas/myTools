"""End-to-end tests for BriefCast transcription parsing, offline summarization, MindVault bridge, CLI, and API."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from briefcast.cli import app as cli_app
from briefcast.history import BriefHistory, save_brief_to_mindvault
from briefcast.summarizer import check_providers, summarize_transcript
from briefcast.transcriber import export_transcript_srt, export_transcript_vtt, parse_subtitle_or_text
from briefcast.web import create_app
from mindvault.store import VaultStore


def test_briefcast_srt_summarize_and_vault_bridge(tmp_path: Path) -> None:
    srt_file = tmp_path / "haftalik_toplanti.srt"
    srt_file.write_text(
        """1
00:00:00,000 --> 00:00:08,000
Herkese merhaba, bugünkü ürün toplantısında yeni masaüstü araç paketimizi konuşacağız.

2
00:00:08,500 --> 00:00:18,000
Öncelikle FileCraft için PDF sıkıştırma ve çevrimdışı OCR modüllerinin bu hafta tamamlanması gerekiyor.

3
00:00:18,500 --> 00:00:29,000
Karar verildi: tüm araçlar hem bağımsız exe olarak derlenecek hem de komut satırından çalışacak.

4
00:00:30,000 --> 00:00:40,000
Said cuma gününe kadar GitHub özel reposunu hazırlayıp sürüm paketlerini yükleyecek.
""",
        encoding="utf-8",
    )

    parsed = parse_subtitle_or_text(srt_file)
    assert len(parsed["segments"]) == 4
    assert parsed["duration_sec"] == 40.0

    # Roundtrip SRT & VTT export
    assert "00:00:08,500 --> 00:00:18,000" in export_transcript_srt(parsed["segments"])
    assert "WEBVTT" in export_transcript_vtt(parsed["segments"])

    # Offline Smart Summarizer
    sm = summarize_transcript(
        parsed["text"],
        segments=parsed["segments"],
        template="meeting",
        provider="offline",
        title="Haftalık Ürün Toplantısı",
    )
    assert sm["provider_used"] == "offline-smart"
    assert "## Ana Özet" in sm["summary_markdown"]
    assert len(sm["action_items"]) >= 2
    assert len(sm["keywords"]) >= 3

    # History + Cross-tool bridge into MindVault
    hist = BriefHistory(tmp_path / "brief_hist.db")
    sess = hist.save_session({**parsed, **sm, "title": "Haftalık Ürün Toplantısı"})
    assert sess["id"] >= 1
    assert len(hist.list_sessions()) == 1

    vault_db = tmp_path / "shared_vault.db"
    bridge = save_brief_to_mindvault(sess, vault_db=vault_db)
    assert bridge["saved"] is True

    # Verify MindVault indexed the meeting summary & transcript!
    vs = VaultStore(vault_db)
    found = vs.search("GitHub ozel repo")
    assert len(found) == 1
    assert found[0]["item_type"] == "meeting"


def test_briefcast_cli_and_web(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MYTOOLS_DATA_DIR", str(tmp_path / "appdata"))
    txt = tmp_path / "notlar.txt"
    txt.write_text(
        "Yeni ürün lansmanı için tasarım planı hazırlandı.\n"
        "Pazartesi günü testler yapılacak ve rapor gönderilecek.\n"
        "Performans hedefleri başarıyla onaylandı.\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    r_ver = runner.invoke(cli_app, ["--version"])
    assert r_ver.exit_code == 0 and "BriefCast" in r_ver.output

    out_md = tmp_path / "ozet.md"
    r_sum = runner.invoke(
        cli_app,
        ["summarize", str(txt), "--template", "meeting", "--provider", "offline", "-o", str(out_md), "--save-to-vault", "--json"],
    )
    assert r_sum.exit_code == 0
    payload = json.loads(r_sum.output)
    assert payload["vault_sync"]["saved"] is True
    assert out_md.is_file()

    assert check_providers()["offline"]["available"] is True

    client = TestClient(create_app(db_path=tmp_path / "web_hist.db"))
    assert client.get("/api/health").status_code == 200
    assert "BriefCast" in client.get("/").text
