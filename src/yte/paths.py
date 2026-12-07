"""Locate bundled tools, cache and temporary directories."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "YoutubeTextExtractor"


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    if frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def tools_dir() -> Path:
    return app_dir() / "tools"


def user_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def model_dir() -> Path:
    path = user_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def temp_root() -> Path:
    base = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".")
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    path = user_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _which(name: str) -> Path | None:
    found = shutil.which(name)
    return Path(found) if found else None


def _first_existing(candidates: list[Path]) -> Path | None:
    for item in candidates:
        if item.is_file():
            return item
    return None


def ytdlp_exe() -> Path:
    found = _first_existing(
        [
            tools_dir() / "yt-dlp.exe",
            app_dir() / "yt-dlp.exe",
        ]
    )
    if found:
        return found
    found = _which("yt-dlp.exe") or _which("yt-dlp")
    if found:
        return found
    raise FileNotFoundError("Не найден yt-dlp.exe. Положите его в папку tools.")


def deno_exe() -> Path | None:
    return _first_existing(
        [
            tools_dir() / "deno.exe",
            app_dir() / "deno.exe",
        ]
    ) or _which("deno.exe") or _which("deno")


def ffmpeg_exe() -> Path:
    found = _first_existing(
        [
            tools_dir() / "ffmpeg.exe",
            app_dir() / "ffmpeg.exe",
        ]
    )
    if found:
        return found
    found = _which("ffmpeg.exe") or _which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError("Не найден FFmpeg.")


def ffprobe_exe() -> Path:
    found = _first_existing(
        [
            tools_dir() / "ffprobe.exe",
            app_dir() / "ffprobe.exe",
        ]
    )
    if found:
        return found
    found = _which("ffprobe.exe") or _which("ffprobe")
    if found:
        return found
    raise FileNotFoundError("Не найден ffprobe.")


def tool_search_path() -> str:
    parts = [str(tools_dir()), str(app_dir()), os.environ.get("PATH", "")]
    ffmpeg = _which("ffmpeg")
    if ffmpeg:
        parts.insert(0, str(ffmpeg.parent))
    return os.pathsep.join(p for p in parts if p)
