import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import tkinter as tk

from yte.app import ExtractorApp
from yte.clipboard import (
    copy_all_from,
    copy_from,
    install_clipboard_shortcuts,
    os_clipboard_text,
    set_os_clipboard,
)
from yte.models import TextResult, TrackKind

SAMPLE = "Распознанный текст: привет, это проверка буфера.\nВторая строка."


def _root() -> tk.Tk:
    root = tk.Tk()
    root.geometry("360x160+40+40")
    install_clipboard_shortcuts(root)
    root.update()
    return root


class CopyResultTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _root()

    def tearDown(self) -> None:
        self.root.destroy()

    def test_win32_clipboard_roundtrip(self) -> None:
        set_os_clipboard(self.root, SAMPLE)
        self.root.update()
        self.assertEqual(os_clipboard_text(), SAMPLE)

    def test_copy_all_from_text(self) -> None:
        text = tk.Text(self.root)
        text.insert("1.0", SAMPLE)
        self.assertTrue(copy_all_from(text))
        self.root.update()
        self.assertEqual(os_clipboard_text(), SAMPLE)

    def test_copy_from_uses_all_when_nothing_selected(self) -> None:
        text = tk.Text(self.root)
        text.insert("1.0", SAMPLE)
        text.mark_set("insert", "1.0")
        self.assertTrue(copy_from(text, all_if_empty=True))
        self.root.update()
        self.assertEqual(os_clipboard_text(), SAMPLE)

    def test_copy_from_uses_selection(self) -> None:
        text = tk.Text(self.root)
        text.insert("1.0", SAMPLE)
        needle = "Распознанный текст:"
        text.tag_add("sel", "1.0", f"1.0+{len(needle)}c")
        self.assertTrue(copy_from(text, all_if_empty=True))
        self.root.update()
        self.assertEqual(os_clipboard_text(), needle)


class AppCopyUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = ExtractorApp()
        self.app.update()

    def tearDown(self) -> None:
        self.app.destroy()

    def test_two_copy_buttons_and_context_menu(self) -> None:
        result = TextResult(
            title="Demo",
            video_id="abc",
            requested_lang="ru",
            result_lang="ru",
            spoken_lang="ru",
            source=TrackKind.LOCAL,
            source_label="распознано на ПК",
            text=SAMPLE,
            txt_name="Demo [abc].ru.txt",
        )
        self.app._show_text(result)
        self.app.update()
        self.assertEqual(str(self.app.copy_btn.cget("state")), "normal")
        self.assertEqual(str(self.app.copy_all_btn.cget("state")), "normal")
        labels = [self.app._text_menu.entrycget(i, "label") for i in (0, 1)]
        self.assertEqual(labels, ["Копировать", "Копировать всё"])

        self.app._copy()
        self.app.update()
        self.assertEqual(os_clipboard_text(), SAMPLE)
        self.assertIn("буфер", self.app.stage_var.get())

        set_os_clipboard(self.app, "wipe")
        needle = "Распознанный текст:"
        self.app.text.tag_add("sel", "1.0", f"1.0+{len(needle)}c")
        self.app._copy_selection()
        self.app.update()
        self.assertEqual(os_clipboard_text(), needle)

        set_os_clipboard(self.app, "wipe")
        self.app.text.tag_remove("sel", "1.0", "end")
        self.app.text.focus_set()
        self.app.update()
        self.assertTrue(copy_from(self.app.text, all_if_empty=True))
        self.app.update()
        self.assertEqual(os_clipboard_text(), SAMPLE)
        self.app._text_menu.invoke(1)
        self.app.update()
        self.assertEqual(os_clipboard_text(), SAMPLE)


if __name__ == "__main__":
    unittest.main()
