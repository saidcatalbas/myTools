"""Audio/Video/YouTube/Subtitle ingestion and local faster-whisper transcription."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from mytools_common.paths import find_ffmpeg, find_ffprobe, get_models_dir
from mytools_common.text_utils import format_duration, format_srt_timestamp, format_vtt_timestamp

_MODEL_CACHE: dict[tuple[str, str, str], Any] = {}
_MODEL_LOCK = threading.Lock()

AVAILABLE_WHISPER_MODELS = [
    {"id": "tiny", "label": "Tiny (En hızlı, ~75 MB)", "size_mb": 75},
    {"id": "base", "label": "Base (Hızlı & dengeli, ~145 MB)", "size_mb": 145},
    {"id": "small", "label": "Small (Türkçe için önerilen, ~465 MB)", "size_mb": 465},
    {"id": "medium", "label": "Medium (Yüksek doğruluk, ~1.5 GB)", "size_mb": 1500},
    {"id": "large-v3-turbo", "label": "Large-v3-Turbo (En yüksek kalite, ~1.6 GB)", "size_mb": 1600},
]

ProgressCB = Optional[Callable[[str, float], None]]


def _notify(cb: ProgressCB, msg: str, pct: float) -> None:
    if cb:
        try:
            cb(msg, max(0.0, min(100.0, pct)))
        except Exception:
            pass


def probe_duration(media_path: Path) -> float:
    ffprobe = find_ffprobe()
    if not ffprobe:
        return 0.0
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", str(media_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if proc.returncode == 0:
            return float(json.loads(proc.stdout).get("format", {}).get("duration", 0) or 0)
    except Exception:
        pass
    return 0.0


def prepare_wav_16k(input_path: str | Path, output_wav: str | Path) -> Path:
    """Convert any audio/video file to clean 16 kHz mono PCM WAV using FFmpeg."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg bulunamadı. Ses/video işlemek için FFmpeg gereklidir.")
    out = Path(output_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-i", str(input_path),
        "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
        str(out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg ses dönüştürme hatası: {(proc.stderr or '')[-500:]}")
    return out


def _get_whisper_model(model_name: str, device: str = "cpu", compute_type: str = "int8") -> Any:
    key = (model_name, device, compute_type)
    if key not in _MODEL_CACHE:
        with _MODEL_LOCK:
            if key not in _MODEL_CACHE:
                from faster_whisper import WhisperModel

                cache_dir = get_models_dir() / "whisper"
                cache_dir.mkdir(parents=True, exist_ok=True)
                _MODEL_CACHE[key] = WhisperModel(
                    model_name,
                    device=device,
                    compute_type=compute_type,
                    download_root=str(cache_dir),
                )
    return _MODEL_CACHE[key]


def parse_subtitle_or_text(path: str | Path) -> dict[str, Any]:
    """Parse existing .srt, .vtt, or .txt transcript files directly without re-transcribing."""
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    ext = p.suffix.lower()
    segments: list[dict[str, Any]] = []

    if ext in (".srt", ".vtt"):
        ts_re = re.compile(
            r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
        )
        blocks = re.split(r"\r?\n\r?\n+", raw.strip())
        for blk in blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            ts_idx = next((i for i, ln in enumerate(lines) if ts_re.search(ln)), None)
            if ts_idx is None:
                continue
            m = ts_re.search(lines[ts_idx])
            assert m is not None
            h1, m1, s1, ms1 = int(m.group(1) or 0), int(m.group(2)), int(m.group(3)), int(m.group(4))
            h2, m2, s2, ms2 = int(m.group(5) or 0), int(m.group(6)), int(m.group(7)), int(m.group(8))
            start = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000.0
            end = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000.0
            text = " ".join(lines[ts_idx + 1:])
            text = re.sub(r"<[^>]+>", "", text).strip()
            if text:
                segments.append({"start": round(start, 2), "end": round(end, 2), "text": text})
    else:
        for idx, para in enumerate(re.split(r"\r?\n+", raw.strip())):
            line = para.strip()
            if line:
                segments.append({"start": float(idx * 5), "end": float((idx + 1) * 5), "text": line})

    full_text = "\n".join(s["text"] for s in segments)
    duration = segments[-1]["end"] if segments else 0.0
    return {
        "source": str(p),
        "title": p.stem,
        "language": "unknown",
        "duration_sec": round(duration, 2),
        "segments": segments,
        "text": full_text,
    }


def transcribe_media(
    input_path: str | Path,
    *,
    model_size: str = "small",
    language: Optional[str] = None,
    device: str = "cpu",
    compute_type: str = "int8",
    vad_filter: bool = True,
    progress_cb: ProgressCB = None,
) -> dict[str, Any]:
    """Transcribe local audio/video file (or parse existing subtitle/text file)."""
    src = Path(input_path)
    if not src.is_file():
        raise FileNotFoundError(f"Dosya bulunamadı: {src}")

    if src.suffix.lower() in (".srt", ".vtt", ".txt", ".md"):
        _notify(progress_cb, "Mevcut metin/altyazı okunuyor...", 60.0)
        res = parse_subtitle_or_text(src)
        _notify(progress_cb, "Metin hazır.", 100.0)
        return res

    _notify(progress_cb, "FFmpeg ile ses hazırlanıyor...", 8.0)
    with tempfile.TemporaryDirectory(prefix="bc_wav_") as td:
        wav_path = prepare_wav_16k(src, Path(td) / "audio_16k.wav")
        duration = probe_duration(wav_path)

        _notify(progress_cb, f"Whisper ({model_size}) modeli yükleniyor...", 18.0)
        model = _get_whisper_model(model_size, device=device, compute_type=compute_type)

        _notify(progress_cb, "Ses yazıya dökülüyor...", 25.0)
        lang_arg = None if (not language or language.lower() in ("auto", "otomatik")) else language.lower()
        seg_iter, info = model.transcribe(
            str(wav_path),
            language=lang_arg,
            vad_filter=vad_filter,
            beam_size=5,
        )

        segments: list[dict[str, Any]] = []
        total_dur = max(duration, float(getattr(info, "duration", 0) or 0), 1.0)
        for seg in seg_iter:
            txt = seg.text.strip()
            if txt:
                segments.append({
                    "start": round(float(seg.start), 2),
                    "end": round(float(seg.end), 2),
                    "text": txt,
                })
                pct = 25.0 + min(72.0, (float(seg.end) / total_dur) * 72.0)
                _notify(progress_cb, f"Transkripsiyon: {format_duration(seg.end)} / {format_duration(total_dur)}", pct)

    full_text = " ".join(s["text"] for s in segments).strip()
    _notify(progress_cb, "Transkripsiyon tamamlandı.", 100.0)
    return {
        "source": str(src),
        "title": src.stem,
        "language": getattr(info, "language", lang_arg or "unknown"),
        "language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 3),
        "duration_sec": round(total_dur, 2),
        "model": model_size,
        "segments": segments,
        "text": full_text,
    }


def ingest_youtube(
    url: str,
    *,
    prefer_subtitles: bool = True,
    model_size: str = "small",
    language: Optional[str] = None,
    progress_cb: ProgressCB = None,
) -> dict[str, Any]:
    """Fetch transcript from YouTube/web video via existing captions or audio download + Whisper."""
    import yt_dlp

    _notify(progress_cb, "Video bilgileri çekiliyor...", 5.0)
    with tempfile.TemporaryDirectory(prefix="bc_yt_") as td:
        td_path = Path(td)
        lang_prefs = [language] if language and language not in ("auto", "otomatik") else ["tr", "en"]

        if prefer_subtitles:
            ydl_opts_sub = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitleslangs": lang_prefs,
                "subtitlesformat": "vtt/srt/best",
                "outtmpl": str(td_path / "video.%(ext)s"),
            }
            try:
                with yt_dlp.YoutubeDL(ydl_opts_sub) as ydl:
                    info = ydl.extract_info(url, download=True)
                    title = info.get("title") or "YouTube Video"
                    duration = float(info.get("duration") or 0)
                sub_files = list(td_path.glob("*.vtt")) + list(td_path.glob("*.srt"))
                if sub_files:
                    _notify(progress_cb, "Mevcut altyazı bulundu, işleniyor...", 80.0)
                    parsed = parse_subtitle_or_text(sub_files[0])
                    parsed["title"] = title
                    parsed["source"] = url
                    if duration:
                        parsed["duration_sec"] = round(duration, 2)
                    parsed["method"] = "subtitles"
                    _notify(progress_cb, "Altyazı hazır.", 100.0)
                    return parsed
            except Exception:
                pass

        # Fallback: download audio and run Whisper
        _notify(progress_cb, "Ses indiriliyor (yt-dlp)...", 15.0)
        ffmpeg = find_ffmpeg()
        ydl_opts_audio: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "format": "bestaudio/best",
            "outtmpl": str(td_path / "audio.%(ext)s"),
        }
        if ffmpeg:
            ydl_opts_audio["ffmpeg_location"] = str(Path(ffmpeg).parent)
        with yt_dlp.YoutubeDL(ydl_opts_audio) as ydl:
            info = ydl.extract_info(url, download=True)
            title = info.get("title") or "Web Video"

        audio_files = [p for p in td_path.iterdir() if p.is_file() and not p.suffix.lower() in (".vtt", ".srt", ".json")]
        if not audio_files:
            raise RuntimeError("Video sesi indirilemedi.")
        res = transcribe_media(
            audio_files[0],
            model_size=model_size,
            language=language,
            progress_cb=progress_cb,
        )
        res["title"] = title
        res["source"] = url
        res["method"] = "whisper"
        return res


def export_transcript_srt(segments: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, seg in enumerate(segments, 1):
        blocks.append(
            f"{idx}\n{format_srt_timestamp(seg['start'])} --> {format_srt_timestamp(seg['end'])}\n{seg['text']}\n"
        )
    return "\n".join(blocks)


def export_transcript_vtt(segments: list[dict[str, Any]]) -> str:
    blocks = ["WEBVTT\n"]
    for seg in segments:
        blocks.append(
            f"{format_vtt_timestamp(seg['start'])} --> {format_vtt_timestamp(seg['end'])}\n{seg['text']}\n"
        )
    return "\n".join(blocks)
