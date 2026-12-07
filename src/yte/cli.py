"""Headless helpers for acceptance tests and debugging."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import tempfile
from pathlib import Path

from yte.errors import ExtractorError, TrackDownloadFailed
from yte.jobs import option_from_key, run_job, write_txt
from yte.phases import JobHooks
from yte.paths import temp_root
from yte.youtube import fetch_info, looks_like_youtube_url, ytdlp_version


def _hooks(auto_yes: bool) -> JobHooks:
    def progress(msg: str) -> None:
        print(msg, flush=True)

    def log(msg: str) -> None:
        print(msg, flush=True)

    def confirm(_title: str, _msg: str) -> bool:
        return auto_yes

    def choose(_title: str, options: list[str]) -> int | None:
        return 0 if options else None

    return JobHooks(progress=progress, log=log, confirm=confirm, choose=choose)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YouTube Text Extractor CLI")
    parser.add_argument("--url")
    parser.add_argument("--lang", default="original")
    parser.add_argument("--save-txt")
    parser.add_argument("--save-video-dir")
    parser.add_argument("--info-only", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--keep-work", action="store_true")
    args = parser.parse_args(argv)
    if not args.url or not looks_like_youtube_url(args.url):
        print("Нужна ссылка YouTube.", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="cli_", dir=temp_root()) as work:
        return _extract(args, Path(work))


def _extract(args: argparse.Namespace, work: Path) -> int:
    try:
        info = fetch_info(args.url, workdir=work)
    except ExtractorError as exc:
        print(f"ERROR\t{exc.stage}\t{exc}\t{exc.action}", file=sys.stderr)
        return 1
    summary = {
        "id": info.video_id,
        "title": info.title,
        "original_lang": info.original_lang,
        "ytdlp": info.ytdlp_version or ytdlp_version(),
        "option_count": len(info.options),
        "options": [
            {"key": o.key, "label": o.label, "kind": None if o.kind is None else o.kind.value}
            for o in (info.options if args.info_only else info.options[:8])
        ],
    }
    if args.info_only:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    option = option_from_key(info, args.lang)
    dest = Path(args.save_video_dir) if args.save_video_dir else None
    try:
        job = run_job(
            args.url,
            option,
            save_video=bool(dest),
            dest_dir=dest,
            info=info,
            cancel=threading.Event(),
            hooks=_hooks(auto_yes=args.yes),
            keep_workdir=args.keep_work,
        )
    except TrackDownloadFailed as exc:
        print(json.dumps({"ok": False, "error": str(exc), "fallback": exc.fallback_label, "info": summary}, ensure_ascii=False, indent=2))
        return 3
    except ExtractorError as exc:
        print(json.dumps({"ok": False, "error": str(exc), "stage": exc.stage, "action": exc.action}, ensure_ascii=False, indent=2))
        return 1
    payload = {"ok": not job.errors, "info": summary}
    if job.text:
        payload["text"] = {
            "source": job.text.source.value,
            "source_label": job.text.source_label,
            "result_lang": job.text.result_lang,
            "spoken_lang": job.text.spoken_lang,
            "chars": len(job.text.text),
            "preview": job.text.text[:500],
            "txt_name": job.text.txt_name,
        }
        if args.save_txt:
            path = write_txt(job.text, Path(args.save_txt))
            payload["text"]["path"] = str(path)
    if job.video:
        payload["video"] = {
            "path": str(job.video.path),
            "container": job.video.container,
            "duration": job.video.duration,
            "has_audio": job.video.has_audio,
            "has_video": job.video.has_video,
        }
    if job.errors:
        payload["partial_errors"] = job.errors
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1 if job.errors else 0
