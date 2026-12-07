import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yte.phases import JobHooks, phase


class PhaseLogTests(unittest.TestCase):
    def test_start_then_finish(self) -> None:
        lines: list[str] = []
        hooks = JobHooks(log=lines.append, progress=lambda _m: None)
        with phase(hooks, "Проверка каталога субтитров") as extra:
            extra["detail"] = "нет дорожек"
        joined = "\n".join(lines)
        start = next(i for i, line in enumerate(lines) if "▶ Проверка каталога субтитров" in line)
        finish = next(i for i, line in enumerate(lines) if "✓ Проверка каталога субтитров" in line)
        self.assertLess(start, finish)
        self.assertIn("нет дорожек", joined)

    def test_error_logs_failure_not_success(self) -> None:
        lines: list[str] = []
        hooks = JobHooks(log=lines.append, progress=lambda _m: None)
        with self.assertRaises(RuntimeError):
            with phase(hooks, "Скачивание аудио"):
                raise RuntimeError("сеть")
        self.assertTrue(any("▶ Скачивание аудио" in line for line in lines))
        self.assertTrue(any("✗ Скачивание аудио" in line for line in lines))
        self.assertFalse(any("✓ Скачивание аудио" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
