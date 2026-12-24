"""Audio & Video processing operations powered by FFmpeg."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Optional

from mytools_common.paths import find_ffmpeg, find_ffprobe


def _require_ffmpeg() -> str:
    exe = find_ffmpeg()
    if not exe:
        raise RuntimeError("FFmpeg bulunamadı. Lütfen FFmpeg kurun (ör. `winget install Gyan.FFmpeg`).")
    return exe


def _run_ff(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise RuntimeError(f"FFmpeg hatası: {err}")
    return proc


def media_probe(path: str | Path) -> dict[str, Any]:
    ffprobe = find_ffprobe()
    if not ffprobe:
        raise RuntimeError("ffprobe bulunamadı.")
    p = Path(path)
    cmd = [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(p)]
    proc = _run_ff(cmd)
    data = json.loads(proc.stdout)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {
        "file": str(p),
        "size_bytes": p.stat().st_size,
        "duration_sec": round(float(fmt.get("duration", 0) or 0), 2),
        "format_name": fmt.get("format_long_name") or fmt.get("format_name"),
        "bitrate_kbps": round(int(fmt.get("bit_rate", 0) or 0) / 1000, 1),
        "video": {
            "codec": video.get("codec_name"),
            "width": video.get("width"),
            "height": video.get("height"),
            "fps": video.get("r_frame_rate"),
        } if video else None,
        "audio": {
            "codec": audio.get("codec_name"),
            "sample_rate": audio.get("sample_rate"),
            "channels": audio.get("channels"),
        } if audio else None,
    }


def video_convert_compress(
    input_path: str | Path,
    output_path: str | Path,
    *,
    crf: int = 24,
    max_height: Optional[int] = None,
    preset: str = "medium",
    mute: bool = False,
) -> dict[str, Any]:
    ffmpeg = _require_ffmpeg()
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    orig_size = src.stat().st_size

    cmd = [ffmpeg, "-y", "-i", str(src)]
    if max_height and max_height > 0:
        cmd += ["-vf", f"scale=-2:'min({max_height},ih)'"]

    ext = out.suffix.lower()
    if ext == ".webm":
        cmd += ["-c:v", "libvpx-vp9", "-crf", str(max(15, min(50, crf + 6))), "-b:v", "0"]
        cmd += ["-an"] if mute else ["-c:a", "libopus", "-b:a", "128k"]
    else:
        cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(max(14, min(40, crf))), "-pix_fmt", "yuv420p"]
        cmd += ["-an"] if mute else ["-c:a", "aac", "-b:a", "128k"]
        if ext == ".mp4":
            cmd += ["-movflags", "+faststart"]

    cmd.append(str(out))
    _run_ff(cmd)
    new_size = out.stat().st_size
    return {
        "output": str(out),
        "original_bytes": orig_size,
        "output_bytes": new_size,
        "saved_percent": round((1 - new_size / orig_size) * 100, 1) if orig_size > 0 else 0.0,
    }


def extract_or_convert_audio(
    input_path: str | Path,
    output_path: str | Path,
    *,
    bitrate: str = "192k",
    normalize: bool = False,
    sample_rate: Optional[int] = None,
    mono: bool = False,
) -> dict[str, Any]:
    ffmpeg = _require_ffmpeg()
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = [ffmpeg, "-y", "-i", str(src), "-vn"]
    if normalize:
        cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    if sample_rate:
        cmd += ["-ar", str(sample_rate)]
    if mono:
        cmd += ["-ac", "1"]

    ext = out.suffix.lower()
    if ext == ".mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", bitrate]
    elif ext == ".wav":
        cmd += ["-c:a", "pcm_s16le"]
    elif ext == ".flac":
        cmd += ["-c:a", "flac"]
    elif ext == ".ogg":
        cmd += ["-c:a", "libvorbis", "-b:a", bitrate]
    elif ext == ".m4a":
        cmd += ["-c:a", "aac", "-b:a", bitrate]

    cmd.append(str(out))
    _run_ff(cmd)
    return {"output": str(out), "size_bytes": out.stat().st_size}


def media_trim(
    input_path: str | Path,
    output_path: str | Path,
    *,
    start: str = "0",
    end: Optional[str] = None,
    duration: Optional[str] = None,
    reencode: bool = False,
) -> dict[str, Any]:
    ffmpeg = _require_ffmpeg()
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = [ffmpeg, "-y", "-ss", str(start), "-i", str(src)]
    if duration:
        cmd += ["-t", str(duration)]
    elif end:
        cmd += ["-to", str(end)]
    if not reencode:
        cmd += ["-c", "copy"]
    cmd.append(str(out))
    _run_ff(cmd)
    return {"output": str(out), "size_bytes": out.stat().st_size}


def video_to_gif(
    input_path: str | Path,
    output_path: str | Path,
    *,
    fps: int = 12,
    width: int = 480,
    start: Optional[str] = None,
    duration: Optional[str] = None,
) -> dict[str, Any]:
    ffmpeg = _require_ffmpeg()
    src = Path(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = [ffmpeg, "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", str(src)]
    if duration:
        cmd += ["-t", str(duration)]
    vf = f"fps={fps},scale={width}:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
    cmd += ["-vf", vf, "-loop", "0", str(out)]
    _run_ff(cmd)
    return {"output": str(out), "size_bytes": out.stat().st_size}
