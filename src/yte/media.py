"""FFmpeg/ffprobe helpers for video verification and audio extraction."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from yte.errors import Cancelled, DiskFull, ExtractorError
from yte.models import VideoResult
from yte.paths import ffmpeg_exe, ffprobe_exe, tool_search_path
from yte.subtitles import sanitize_filename

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _env() -> dict[str, str]:
    import os

    env = os.environ.copy()
    env["PATH"] = tool_search_path()
    return env


def run_ff(
    exe: Path,
    args: list[str],
    *,
    cancel: threading.Event | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = [str(exe), *args]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_env(),
        creationflags=CREATE_NO_WINDOW,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    stdout = ""
    stderr = ""
    while True:
        if cancel is not None and cancel.is_set():
            proc.terminate()
            time.sleep(0.3)
            if proc.poll() is None:
                proc.kill()
            try:
                proc.communicate(timeout=2)
            except Exception:
                pass
            raise Cancelled(stage="ffmpeg")
        try:
            stdout, stderr = proc.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            continue
    if proc.returncode not in (0, None):
        low = (stderr or "").lower()
        if "no space" in low or "oserror" in low:
            raise DiskFull(stage="ffmpeg")
        raise ExtractorError(_ffmpeg_error(stderr), stage="ffmpeg", action="Повторите операцию.")
    return subprocess.CompletedProcess(cmd, proc.returncode or 0, stdout, stderr)


def probe(path: Path, *, cancel: threading.Event | None = None) -> dict:
    result = run_ff(
        ffprobe_exe(),
        [
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-print_format",
            "json",
            str(path),
        ],
        cancel=cancel,
    )
    return json.loads(result.stdout or "{}")


def inspect_video(path: Path, *, cancel: threading.Event | None = None) -> VideoResult:
    data = probe(path, cancel=cancel)
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    has_video = any(s.get("codec_type") == "video" for s in streams)
    duration = None
    try:
        duration = float(fmt.get("duration") or 0) or None
    except (TypeError, ValueError):
        duration = None
    if not has_video:
        raise ExtractorError("В файле нет видеопотока.", stage="проверка видео", action="Повторите скачивание.")
    if not has_audio:
        raise ExtractorError("В файле нет звука.", stage="проверка видео", action="Повторите скачивание.")
    return VideoResult(
        path=path,
        container=path.suffix.lower().lstrip(".") or "mp4",
        duration=duration,
        has_audio=True,
        has_video=True,
        note=f"{path.suffix.lstrip('.').upper()}",
    )


def _ffmpeg_error(stderr: str) -> str:
    lines = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
    useful = [
        ln
        for ln in lines
        if not ln.startswith("ffmpeg version")
        and not ln.startswith("  lib")
        and "configuration:" not in ln.lower()
    ]
    picked = useful[-4:] or lines[-4:]
    return " ".join(picked)[:400] or "FFmpeg завершился с ошибкой."


def extract_audio_wav(source: Path, dest: Path, *, cancel: threading.Event | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    source = source.resolve()
    dest = dest.resolve()
    write_to = dest
    if source == dest:
        write_to = dest.with_name(f"{dest.stem}.convert{dest.suffix}")
    run_ff(
        ffmpeg_exe(),
        [
            "-hide_banner",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(write_to),
        ],
        cancel=cancel,
    )
    if write_to != dest:
        dest.unlink(missing_ok=True)
        write_to.replace(dest)
    if not dest.is_file() or dest.stat().st_size == 0:
        raise ExtractorError("Не удалось извлечь звук.", stage="аудио", action="Повторите операцию.")
    return dest


def write_silence_wav(dest: Path, seconds: float = 4.0) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    run_ff(
        ffmpeg_exe(),
        [
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=16000:cl=mono",
            "-t",
            str(seconds),
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
    )
    return dest


def unique_path(directory: Path, filename: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    stem = sanitize_filename(stem)
    candidate = directory / f"{stem}{suffix}"
    index = 1
    while candidate.exists():
        candidate = directory / f"{stem} ({index}){suffix}"
        index += 1
    return candidate


def move_finished(src: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest = unique_path(dest.parent, dest.name)
    shutil.move(str(src), str(dest))
    return dest
