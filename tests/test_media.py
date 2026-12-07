import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yte.media import extract_audio_wav, write_silence_wav


class AudioExtractTests(unittest.TestCase):
    def test_same_path_wav_does_not_fail_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            wav = folder / "audio.wav"
            write_silence_wav(wav, 0.4)
            size_before = wav.stat().st_size
            out = extract_audio_wav(wav, wav)
            self.assertEqual(out.resolve(), wav.resolve())
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 0)
            self.assertGreaterEqual(out.stat().st_size, size_before // 4)

    def test_convert_to_distinct_speech_wav(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            src = folder / "audio.wav"
            dest = folder / "speech.wav"
            write_silence_wav(src, 0.3)
            out = extract_audio_wav(src, dest)
            self.assertEqual(out.name, "speech.wav")
            self.assertTrue(src.is_file())
            self.assertTrue(dest.is_file())


if __name__ == "__main__":
    unittest.main()
