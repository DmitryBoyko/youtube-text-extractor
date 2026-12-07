import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yte.models import Cue
from yte.subtitles import (
    collapse_rolling,
    cues_to_text,
    parse_caption_file,
    parse_json3,
    parse_vtt,
    suggest_txt_name,
    unescape_text,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class SubtitleCleaningTests(unittest.TestCase):
    def test_json3_rolling_and_real_repeat(self) -> None:
        cues = parse_caption_file(FIXTURES / "rolling.json3")
        text = cues_to_text(cues)
        self.assertIn("hello there friend today", text)
        self.assertEqual(text.count("hello there"), 1)
        self.assertIn("да, да", text)
        self.assertIn("a & b ok", text)
        self.assertNotIn("&amp;", text)
        self.assertNotIn("<i>", text)

    def test_vtt_rolling_and_da_da(self) -> None:
        cues = parse_vtt((FIXTURES / "rolling.vtt").read_text(encoding="utf-8"))
        text = cues_to_text(cues)
        self.assertIn("hello there friend today", text)
        self.assertEqual(text.lower().count("there friend"), 1)
        self.assertIn("да, да", text)

    def test_non_overlapping_repeat_kept(self) -> None:
        cues = [
            Cue(0, 800, "да"),
            Cue(2500, 3300, "да"),
        ]
        text = cues_to_text(cues)
        self.assertEqual(text.count("да"), 2)

    def test_html_entities(self) -> None:
        self.assertEqual(unescape_text("Tom &amp; Jerry"), "Tom & Jerry")

    def test_txt_name(self) -> None:
        name = suggest_txt_name('Look / "me": a*model', "KM4Xe6Dlp0Y", "ru")
        self.assertTrue(name.endswith(".ru.txt"))
        self.assertIn("[KM4Xe6Dlp0Y]", name)
        self.assertNotIn("/", name)
        self.assertNotIn("*", name)

    def test_numeric_caption_and_literal_markup_survive_export(self) -> None:
        cues = parse_vtt("WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.000\n2026 &lt;demo&gt; <i>ok</i>")
        self.assertEqual(cues_to_text(cues), "2026 <demo> ok")

    def test_empty_json3_events_without_text(self) -> None:
        data = {"events": [{"tStartMs": 0, "dDurationMs": 10}, {"segs": [{"utf8": "\n"}]}]}
        self.assertEqual(parse_json3(data), [])

    def test_overlapping_full_restatement_frozen_cue(self) -> None:
        cues = [
            Cue(0, 2000, "hello there"),
            Cue(400, 2500, "hello there"),
        ]
        collapsed = collapse_rolling(cues)
        self.assertEqual(len(collapsed), 1)
        self.assertEqual(collapsed[0].text, "hello there")
        self.assertEqual(collapsed[0].end_ms, 2500)
        text = cues_to_text(cues)
        self.assertEqual(text.count("hello there"), 1)


if __name__ == "__main__":
    unittest.main()
