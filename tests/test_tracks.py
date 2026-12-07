import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yte.jobs import option_from_key, run_job, tracks_for_language
from yte.errors import TrackDownloadFailed
from yte.models import TrackKind
from yte.youtube import parse_video_info


class TrackClassificationTests(unittest.TestCase):
    def test_second_job_reuses_metadata_and_retries_same_language(self) -> None:
        raw = {
            "id": "sample", "language": "en",
            "subtitles": {"en": [{"ext": "vtt"}]},
            "automatic_captions": {"en-orig": [{"ext": "vtt"}]},
        }
        with TemporaryDirectory() as folder:
            meta = Path(folder) / "info.json"
            meta.write_text("{}", encoding="utf-8")
            info = parse_video_info(raw, source_url="sample", info_json_path=meta)
            calls = []

            def download(info, track, *, workdir, cancel):
                calls.append(track.kind)
                self.assertEqual(info.info_json_path, meta)
                if track.kind == TrackKind.AUTHOR:
                    raise TrackDownloadFailed("unavailable")
                path = workdir / "en.vtt"
                path.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:02.000\n2026", encoding="utf-8")
                return path

            with patch("yte.jobs.download_caption", side_effect=download):
                for _ in range(2):
                    result = run_job("sample", info.options[0], info=info, save_video=False, dest_dir=None)
                    self.assertEqual(result.text.text, "2026")
                    self.assertEqual(result.text.source, TrackKind.AUTO)
            self.assertEqual(calls, [TrackKind.AUTHOR, TrackKind.AUTO] * 2)

    def test_regional_language_is_explicit(self) -> None:
        raw = {"language": "pt-BR", "subtitles": {"pt-BR": [{}], "pt-PT": [{}]}}
        info = parse_video_info(raw, source_url="sample")
        requested = option_from_key(info, "pt-PT")
        self.assertFalse(requested.is_original)
        self.assertEqual([t.lang for t in tracks_for_language(info, requested.lang)], ["pt-PT"])
        self.assertEqual(tracks_for_language(info, "pt-AO"), [])

    def test_author_beats_auto_and_translation(self) -> None:
        raw = {
            "id": "abc",
            "title": "Demo",
            "webpage_url": "https://www.youtube.com/watch?v=abc",
            "language": "en",
            "subtitles": {
                "en": [{"ext": "json3", "url": "https://x.test/timedtext?lang=en&fmt=json3", "name": "English"}],
                "live_chat": [{"ext": "json", "url": "https://x.test/live_chat"}],
            },
            "automatic_captions": {
                "en": [
                    {
                        "ext": "json3",
                        "name": "English",
                        "url": "https://www.youtube.com/api/timedtext?v=abc&lang=en&kind=asr&fmt=json3",
                    }
                ],
                "ru": [
                    {
                        "ext": "json3",
                        "name": "Russian",
                        "url": "https://www.youtube.com/api/timedtext?v=abc&lang=en&kind=asr&fmt=json3&tlang=ru",
                    }
                ],
            },
        }
        info = parse_video_info(raw, source_url=raw["webpage_url"])
        self.assertEqual([t.kind for t in tracks_for_language(info, "en")], [TrackKind.AUTHOR, TrackKind.AUTO])
        self.assertEqual(tracks_for_language(info, "ru")[0].kind, TrackKind.TRANSLATION)
        self.assertEqual(option_from_key(info, "en").key, "lang:en")
        labels = [o.label for o in info.options]
        self.assertTrue(any("субтитры автора" in label for label in labels if "Английский" in label or "English" in label or "оригинала" in label))
        self.assertTrue(any("автоперевод YouTube" in o.label for o in info.options if o.lang == "ru"))
        self.assertFalse(any("live_chat" in (o.lang or "") for o in info.options))
        self.assertEqual(info.options[0].key, "original")
        self.assertEqual(info.options[0].kind, TrackKind.AUTHOR)

    def test_auto_original_when_no_author(self) -> None:
        raw = {
            "id": "xyz",
            "title": "Auto only",
            "webpage_url": "https://youtu.be/xyz",
            "language": "en",
            "subtitles": {},
            "automatic_captions": {
                "en-orig": [
                    {
                        "ext": "json3",
                        "name": "English (Original)",
                        "url": "https://www.youtube.com/api/timedtext?lang=en&kind=asr&fmt=json3",
                    }
                ]
            },
        }
        info = parse_video_info(raw, source_url=raw["webpage_url"])
        self.assertEqual(info.tracks[0].kind, TrackKind.AUTO)
        self.assertIn("автосубтитры", info.options[0].label)


if __name__ == "__main__":
    unittest.main()
