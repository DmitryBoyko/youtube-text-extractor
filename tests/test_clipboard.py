import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import tkinter as tk
from tkinter import ttk

from yte.clipboard import (
    VK_A,
    VK_V,
    copy_from,
    install_clipboard_shortcuts,
    os_clipboard_text,
    paste_into,
    select_all,
)


def _root() -> tk.Tk:
    root = tk.Tk()
    root.geometry("320x80+40+40")
    install_clipboard_shortcuts(root)
    root.update()
    return root


class ClipboardHelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _root()

    def tearDown(self) -> None:
        self.root.destroy()

    def test_paste_into_entry(self) -> None:
        entry = ttk.Entry(self.root)
        entry.pack()
        entry.insert(0, "keep ")
        self.root.clipboard_clear()
        self.root.clipboard_append("pasted")
        self.root.update()
        entry.icursor("end")
        self.assertTrue(paste_into(entry))
        self.assertEqual(entry.get(), "keep pasted")

    def test_select_all_and_replace_selection(self) -> None:
        entry = ttk.Entry(self.root)
        entry.pack()
        entry.insert(0, "old")
        select_all(entry)
        self.root.clipboard_clear()
        self.root.clipboard_append("new")
        paste_into(entry)
        self.assertEqual(entry.get(), "new")

    def test_control_keypress_event_pastes(self) -> None:
        entry = ttk.Entry(self.root)
        entry.pack()
        self.root.deiconify()
        entry.focus_set()
        self.root.update()
        self.root.clipboard_clear()
        self.root.clipboard_append("from-event")
        self.root.update_idletasks()
        entry.event_generate("<Control-KeyPress>", keycode=VK_V, state=0x4)
        self.root.update()
        self.assertIn("from-event", entry.get())

    def test_readonly_text_ignores_paste(self) -> None:
        text = tk.Text(self.root)
        text._yte_readonly = True  # type: ignore[attr-defined]
        text.insert("1.0", "locked")
        self.root.clipboard_clear()
        self.root.clipboard_append("nope")
        self.assertFalse(paste_into(text))
        self.assertEqual(text.get("1.0", "end-1c"), "locked")

    def test_ctrl_c_copies_all_when_nothing_selected(self) -> None:
        text = tk.Text(self.root)
        text.pack()
        text.insert("1.0", "весь результат")
        text.focus_set()
        self.root.update()
        self.assertTrue(copy_from(text, all_if_empty=True))
        self.root.update()
        self.assertEqual(os_clipboard_text(), "весь результат")

    def test_copy_from_empty_widget_fails(self) -> None:
        text = tk.Text(self.root)
        self.assertFalse(copy_from(text))
        self.assertFalse(copy_from(text, all_if_empty=False))


if __name__ == "__main__":
    unittest.main()
