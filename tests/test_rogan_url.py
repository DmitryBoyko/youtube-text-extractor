"""Regression for the user's Joe Rogan URL: captions must parse, no ffmpeg in-place crash."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yte.jobs import get_text_for_option
from yte.paths import temp_root
from yte.phases import JobHooks
from yte.subtitles import cues_to_text, parse_caption_file
from yte.youtube import download_caption, fetch_info, normalize_url

ROGAN = "https://www.youtube.com/watch?v=bS4EUJbrDco&list=WL&index=4&t=42s"


class RoganUrlTests(unittest.TestCase):
    def test_playlist_url_normalizes_to_that_video(self) -> None:
        self.assertIn("bS4EUJbrDco", normalize_url(ROGAN))

    def test_auto_captions_parse_to_text(self) -> None:
        work = temp_root() / "test_rogan"
        work.mkdir(parents=True, exist_ok=True)
        info = fetch_info(ROGAN, workdir=work)
        self.assertEqual(info.video_id, "bS4EUJbrDco")
        auto = next((t for t in info.tracks if t.kind.value in {"auto", "author"} and "en" in t.lang.lower()), None)
        self.assertIsNotNone(auto, "expected English captions")
        path = download_caption(info, auto, workdir=work)
        cues = parse_caption_file(path)
        text = cues_to_text(cues)
        self.assertGreater(len(cues), 10)
        self.assertGreater(len(text), 200)
        self.assertNotIn("end_ms", text)

    def test_get_text_original_uses_captions_not_ffmpeg(self) -> None:
        work = temp_root() / "test_rogan_job"
        work.mkdir(parents=True, exist_ok=True)
        info = fetch_info(ROGAN, workdir=work)
        logs: list[str] = []
        hooks = JobHooks(log=logs.append, progress=lambda _m: None, confirm=lambda t, m: True)
        result = get_text_for_option(
            info,
            info.options[0],
            workdir=work,
            video_path=None,
            cancel=None,
            hooks=hooks,
        )
        joined = "\n".join(logs)
        self.assertGreater(len(result.text), 200)
        self.assertIn("субтитры", result.source_label.casefold() + joined.casefold())
        self.assertNotIn("cannot assign to field", joined)
        self.assertNotIn("cannot edit existing files in-place", joined)
        self.assertNotIn("Скачивание аудио", joined)


if __name__ == "__main__":
    unittest.main()
