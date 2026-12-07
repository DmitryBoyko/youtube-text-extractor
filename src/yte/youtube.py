"""yt-dlp process wrapper: metadata, captions, audio and video."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from yte.errors import (
    Cancelled,
    DiskFull,
    NetworkFailure,
    VideoUnavailable,
    YoutubeRestricted,
)
from yte.langs import base_lang, canonical_lang, display_lang
from yte.models import (
    AudioTrack,
    CaptionFormat,
    CaptionTrack,
    KIND_RANK,
    LanguageOption,
    TrackKind,
    VideoInfo,
)
from yte.paths import deno_exe, tool_search_path, ytdlp_exe

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
LIVE_CHAT_RE = re.compile(r"^live_chat", re.I)

YOUTUBE_URL_RE = re.compile(
    r"(https?://)?(www\.|m\.)?(youtube\.com|youtu\.be|youtube-nocookie\.com)/",
    re.I,
)


def looks_like_youtube_url(value: str) -> bool:
    text = (value or "").strip()
    if not text:
        return False
    if YOUTUBE_URL_RE.match(text):
        return True
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", text):
        return True
    return False


def normalize_url(value: str) -> str:
    text = (value or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", text):
        return f"https://www.youtube.com/watch?v={text}"
    if YOUTUBE_URL_RE.match(text) and not text.lower().startswith(("http://", "https://")):
        return "https://" + text
    return text


def ytdlp_version() -> str:
    proc = subprocess.run(
        [str(ytdlp_exe()), "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
        env=_env(),
    )
    return (proc.stdout or proc.stderr or "").strip()


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PATH"] = tool_search_path()
    env["PYTHONUTF8"] = "1"
    return env


def _raise_from_output(text: str, *, stage: str) -> None:
    low = (text or "").lower()
    if any(token in low for token in ("no space", "not enough space", "oserror: [errno 28]", "недостаточно места")):
        raise DiskFull(stage=stage)
    if any(
        token in low
        for token in (
            "video unavailable",
            "private video",
            "this video is not available",
            "has been removed",
            "account associated with this video has been terminated",
        )
    ):
        raise VideoUnavailable()
    if any(
        token in low
        for token in (
            "sign in to confirm",
            "confirm you’re not a bot",
            "confirm you're not a bot",
            "http error 429",
            "too many requests",
            "429",
        )
    ):
        raise YoutubeRestricted()
    if any(
        token in low
        for token in (
            "unable to download",
            "urlopen error",
            "getaddrinfo failed",
            "timed out",
            "network is unreachable",
            "connection reset",
            "temporary failure in name resolution",
            "failed to resolve",
        )
    ):
        raise NetworkFailure(stage=stage)


def run_ytdlp(
    args: list[str],
    *,
    cancel: threading.Event | None = None,
    cwd: Path | None = None,
    capture_json: bool = False,
) -> subprocess.CompletedProcess[str]:
    cmd = [
        str(ytdlp_exe()),
        "--no-playlist",
        "--newline",
        "--no-colors",
        "--encoding",
        "utf-8",
        "--retries",
        "3",
        "--fragment-retries",
        "3",
    ]
    deno = deno_exe()
    if deno:
        cmd.extend(["--js-runtimes", f"deno:{deno}"])
    cmd.extend(args)
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(cwd) if cwd else None,
        env=_env(),
        creationflags=CREATE_NO_WINDOW,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    chunks_out: list[str] = []
    chunks_err: list[str] = []

    def _read(stream, bucket: list[str]) -> None:
        try:
            while True:
                line = stream.readline()
                if line == "":
                    break
                bucket.append(line)
        finally:
            try:
                stream.close()
            except OSError:
                pass

    t_out = threading.Thread(target=_read, args=(proc.stdout, chunks_out), daemon=True)
    t_err = threading.Thread(target=_read, args=(proc.stderr, chunks_err), daemon=True)
    t_out.start()
    t_err.start()
    try:
        while proc.poll() is None:
            if cancel is not None and cancel.is_set():
                proc.terminate()
                time.sleep(0.4)
                if proc.poll() is None:
                    proc.kill()
                raise Cancelled(stage="yt-dlp")
            time.sleep(0.08)
        t_out.join(timeout=2)
        t_err.join(timeout=2)
    except Cancelled:
        t_out.join(timeout=1)
        t_err.join(timeout=1)
        raise
    stdout = "".join(chunks_out)
    stderr = "".join(chunks_err)
    if proc.returncode not in (0, None):
        combined = stderr + "\n" + stdout
        _raise_from_output(combined, stage="yt-dlp")
        raise NetworkFailure(combined.strip()[-800:] or "yt-dlp завершился с ошибкой.", stage="yt-dlp")
    return subprocess.CompletedProcess(cmd, proc.returncode or 0, stdout, stderr)


def _format_from_entry(entry: dict) -> CaptionFormat:
    url = entry.get("url") or ""
    query = parse_qs(urlparse(url).query)
    tlang = (query.get("tlang") or [None])[0]
    source_lang = (query.get("lang") or [None])[0]
    kind_query = (query.get("kind") or [None])[0]
    return CaptionFormat(
        ext=str(entry.get("ext") or ""),
        url=url or None,
        name=entry.get("name"),
        tlang=tlang,
        source_lang=source_lang,
        kind_query=kind_query,
    )


def _classify_auto(lang_key: str, formats: list[CaptionFormat], original_lang: str | None) -> tuple[TrackKind, str | None]:
    json3 = next((item for item in formats if item.ext == "json3"), None)
    sample = json3 or (formats[0] if formats else CaptionFormat(ext=""))
    name = (sample.name or "").lower()
    tlang = sample.tlang
    source = sample.source_lang
    if tlang and canonical_lang(tlang).lower() != canonical_lang(source or "").lower():
        return TrackKind.TRANSLATION, source or original_lang
    if lang_key.lower().endswith("-orig") or "original" in name:
        return TrackKind.AUTO, source or canonical_lang(lang_key)
    if sample.kind_query == "asr" and not tlang:
        return TrackKind.AUTO, source or original_lang
    if original_lang and base_lang(lang_key) != base_lang(original_lang) and not lang_key.lower().endswith("-orig"):
        return TrackKind.TRANSLATION, original_lang
    if sample.kind_query == "asr":
        return TrackKind.AUTO, source or original_lang
    return TrackKind.UNKNOWN, source or original_lang


def _skip_lang(lang: str) -> bool:
    return bool(LIVE_CHAT_RE.match(lang or ""))


def parse_video_info(raw: dict, *, source_url: str, info_json_path: Path | None = None) -> VideoInfo:
    original = raw.get("language") or raw.get("original_language")
    original = canonical_lang(original) or None
    tracks: list[CaptionTrack] = []

    for lang, entries in (raw.get("subtitles") or {}).items():
        if _skip_lang(lang) or not entries:
            continue
        formats = [_format_from_entry(e) for e in entries if isinstance(e, dict)]
        youtube_name = next((item.name for item in formats if item.name), None)
        tracks.append(
            CaptionTrack(
                lang=lang,
                display_lang=display_lang(lang, youtube_name),
                kind=TrackKind.AUTHOR,
                formats=formats,
                source_lang=original,
                youtube_name=youtube_name,
            )
        )

    for lang, entries in (raw.get("automatic_captions") or {}).items():
        if _skip_lang(lang) or not entries:
            continue
        formats = [_format_from_entry(e) for e in entries if isinstance(e, dict)]
        kind, source_lang = _classify_auto(lang, formats, original)
        youtube_name = next((item.name for item in formats if item.name), None)
        tracks.append(
            CaptionTrack(
                lang=lang,
                display_lang=display_lang(canonical_lang(lang), youtube_name),
                kind=kind,
                formats=formats,
                source_lang=source_lang,
                youtube_name=youtube_name,
            )
        )

    grouped: dict[str, CaptionTrack] = {}
    for track in tracks:
        key = canonical_lang(track.lang)
        current = grouped.get(key)
        if current is None or KIND_RANK[track.kind] < KIND_RANK[current.kind]:
            grouped[key] = track

    best_tracks = list(grouped.values())
    options: list[LanguageOption] = []
    orig_key = canonical_lang(original) if original else ""
    orig_track = grouped.get(orig_key) if orig_key else None
    if orig_track and orig_track.kind == TrackKind.TRANSLATION:
        orig_track = None
    if orig_track is None and orig_key:
        orig_track = next((t for t in best_tracks if base_lang(t.lang) == base_lang(orig_key) and t.kind != TrackKind.TRANSLATION), None)
    if orig_track is None and not orig_key:
        native = {canonical_lang(t.lang) for t in tracks if t.kind == TrackKind.AUTO}
        if len(native) == 1:
            orig_key = native.pop()
            orig_track = grouped[orig_key]
            original = orig_key or original
    orig_name = display_lang(original) if original else None
    if orig_track:
        orig_label = f"Язык оригинала — {orig_track.list_label}"
        options.append(
            LanguageOption(
                key="original",
                label=orig_label,
                lang=canonical_lang(orig_track.lang) or original,
                kind=orig_track.kind,
                is_original=True,
                track=orig_track,
            )
        )
    else:
        hint = f" — {orig_name}" if orig_name else ""
        options.append(
            LanguageOption(
                key="original",
                label=f"Язык оригинала{hint} · распознать на ПК" if hint else "Язык оригинала · распознать на ПК",
                lang=original,
                kind=TrackKind.LOCAL,
                is_original=True,
                track=None,
            )
        )

    for key, track in sorted(grouped.items(), key=lambda item: item[1].display_lang.casefold()):
        options.append(
            LanguageOption(
                key=f"lang:{key}",
                label=track.list_label,
                lang=key,
                kind=track.kind,
                is_original=False,
                track=track,
            )
        )

    audio: list[AudioTrack] = []
    seen_audio: set[str] = set()
    for fmt in raw.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        vcodec = fmt.get("vcodec") or "none"
        acodec = fmt.get("acodec") or "none"
        if vcodec not in ("none", None) or acodec in ("none", None, "none"):
            continue
        lang = fmt.get("language")
        note = fmt.get("format_note") or ""
        fid = str(fmt.get("format_id") or "")
        marker = f"{lang}|{note}|{fmt.get('ext')}"
        if marker in seen_audio:
            continue
        seen_audio.add(marker)
        is_original = "original" in note.lower() or (original and lang and base_lang(lang) == base_lang(original) and "dub" not in note.lower())
        label_lang = display_lang(lang) if lang else "без метки"
        audio.append(
            AudioTrack(
                format_id=fid,
                language=lang,
                name=f"{label_lang} · {note or fmt.get('ext') or fid}",
                note=note,
                is_original=bool(is_original),
            )
        )

    return VideoInfo(
        video_id=str(raw.get("id") or ""),
        title=str(raw.get("title") or raw.get("id") or "video"),
        url=str(raw.get("original_url") or raw.get("webpage_url") or source_url),
        webpage_url=str(raw.get("webpage_url") or source_url),
        duration=raw.get("duration"),
        original_lang=original,
        original_lang_name=orig_name,
        tracks=tracks,
        options=options,
        audio_tracks=audio,
        info_json_path=info_json_path,
        ytdlp_version=ytdlp_version(),
    )


def fetch_info(url: str, *, workdir: Path, cancel: threading.Event | None = None) -> VideoInfo:
    workdir.mkdir(parents=True, exist_ok=True)
    target = normalize_url(url)
    result = run_ytdlp(
        ["--skip-download", "--dump-single-json", "--no-write-playlist-metafiles", target],
        cancel=cancel,
        cwd=workdir,
        capture_json=True,
    )
    raw = json.loads(result.stdout)
    info_path = workdir / "info.json"
    info_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return parse_video_info(raw, source_url=target, info_json_path=info_path)


def _caption_args(track: CaptionTrack) -> list[str]:
    lang = track.lang
    args = [
        "--skip-download",
        "--sub-langs",
        lang,
        "--sub-format",
        "json3/vtt/best",
        "--sleep-subtitles",
        "0",
    ]
    if track.kind == TrackKind.AUTHOR:
        args.extend(["--write-subs", "--no-write-auto-subs"])
    else:
        args.extend(["--write-auto-subs", "--no-write-subs"])
    return args


def download_caption(
    info: VideoInfo,
    track: CaptionTrack,
    *,
    workdir: Path,
    cancel: threading.Event | None = None,
) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    # Each attempt must only see files written for this source and language.
    workdir = Path(tempfile.mkdtemp(prefix="captions_", dir=workdir))
    out_tmpl = str(workdir / "%(id)s.%(ext)s")
    args = _caption_args(track)
    args.extend(["-o", out_tmpl])
    if info.info_json_path and info.info_json_path.is_file():
        args.extend(["--load-info-json", str(info.info_json_path)])
    else:
        args.append(info.webpage_url)
    run_ytdlp(args, cancel=cancel, cwd=workdir)
    candidates = list(workdir.glob(f"{info.video_id}*.json3")) + list(workdir.glob(f"{info.video_id}*.vtt")) + list(
        workdir.glob(f"{info.video_id}*.srt")
    )
    # Prefer the language we asked for.
    lang_hint = canonical_lang(track.lang).lower()
    ranked = sorted(
        candidates,
        key=lambda p: (
            0 if lang_hint and lang_hint in p.name.lower() else 1,
            0 if p.suffix == ".json3" else 1,
            p.name,
        ),
    )
    if not ranked:
        raise NetworkFailure("YouTube не отдал файл субтитров.", stage="скачивание субтитров")
    return ranked[0]


def download_audio(
    info: VideoInfo,
    *,
    workdir: Path,
    format_id: str | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(workdir / "audio.%(ext)s")
    fmt = format_id or "bestaudio/best"
    args = ["-f", fmt, "-o", out_tmpl, "--no-keep-video"]
    if info.info_json_path and info.info_json_path.is_file():
        args.extend(["--load-info-json", str(info.info_json_path)])
    else:
        args.append(info.webpage_url)
    try:
        run_ytdlp(args, cancel=cancel, cwd=workdir)
    except Cancelled:
        for leftover in workdir.glob("audio.*"):
            leftover.unlink(missing_ok=True)
        raise
    files = [p for p in workdir.glob("audio.*") if p.is_file() and p.suffix.lower() not in {".part", ".ytdl", ".json"}]
    if not files:
        raise NetworkFailure("Не удалось скачать аудио.", stage="скачивание аудио")
    return max(files, key=lambda p: p.stat().st_size)


def download_video(
    info: VideoInfo,
    *,
    workdir: Path,
    cancel: threading.Event | None = None,
) -> Path:
    """Save muxed video+audio, preferring MP4 up to 720p, MKV otherwise."""
    workdir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(workdir / "video.%(ext)s")
    fmt = (
        "bv*[height<=720][vcodec^=avc1]+ba[acodec^=mp4a]/"
        "bv*[height<=720][ext=mp4]+ba[ext=m4a]/"
        "bv*[height<=720]+ba/"
        "b[height<=720]"
    )
    args = [
        "-f",
        fmt,
        "-S",
        "res:720,ext:mp4:m4a",
        "--merge-output-format",
        "mp4",
        "-o",
        out_tmpl,
    ]
    if info.info_json_path and info.info_json_path.is_file():
        args.extend(["--load-info-json", str(info.info_json_path)])
    else:
        args.append(info.webpage_url)
    try:
        run_ytdlp(args, cancel=cancel, cwd=workdir)
    except Cancelled:
        for leftover in workdir.glob("video.*"):
            leftover.unlink(missing_ok=True)
        raise
    except (NetworkFailure, YoutubeRestricted):
        args = [
            "-f",
            "bv*[height<=720]+ba/b[height<=720]",
            "--merge-output-format",
            "mkv",
            "-o",
            out_tmpl,
        ]
        if info.info_json_path and info.info_json_path.is_file():
            args.extend(["--load-info-json", str(info.info_json_path)])
        else:
            args.append(info.webpage_url)
        try:
            run_ytdlp(args, cancel=cancel, cwd=workdir)
        except Cancelled:
            for leftover in workdir.glob("video.*"):
                leftover.unlink(missing_ok=True)
            raise
    files = [
        p
        for p in workdir.glob("video.*")
        if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
    ]
    if not files:
        raise NetworkFailure("Не удалось сохранить видеофайл.", stage="скачивание видео")
    return max(files, key=lambda p: p.stat().st_size)
