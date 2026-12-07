"""Prove two copy paths put recognized text on the Windows clipboard."""

from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import tkinter as tk  # noqa: E402

from yte.app import ExtractorApp  # noqa: E402
from yte.clipboard import VK_C, os_clipboard_text, set_os_clipboard  # noqa: E402
from yte.models import TextResult, TrackKind  # noqa: E402

VK_CONTROL = 0x11
VK_C = 0x43
KEYEVENTF_KEYUP = 0x0002
SAMPLE = "YTE_COPY_PROOF распознанный текст — проверка буфера обмена."


def send_ctrl(vk: int) -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def pump(root: tk.Misc, seconds: float = 0.4) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        root.update()
        time.sleep(0.02)


def foreground(root: tk.Tk) -> None:
    root.update_idletasks()
    root.deiconify()
    root.lift()
    root.attributes("-topmost", True)
    root.focus_force()
    root.update()
    hwnd = int(root.wm_frame(), 16)
    ctypes.windll.user32.SetForegroundWindow(hwnd)
    root.update()


def main() -> int:
    app = ExtractorApp()
    foreground(app)
    result = TextResult(
        title="Copy proof",
        video_id="copy1",
        requested_lang="ru",
        result_lang="ru",
        spoken_lang="ru",
        source=TrackKind.LOCAL,
        source_label="распознано на ПК",
        text=SAMPLE,
        txt_name="Copy proof [copy1].ru.txt",
    )
    app._show_text(result)
    app.update()

    app._copy()
    pump(app, 0.3)
    got_button = os_clipboard_text()
    print("after_copy_all_button:", repr(got_button[:80]))
    ok_button = got_button == SAMPLE

    set_os_clipboard(app, "WIPE_BEFORE_CTRL_C")
    app.text.tag_remove("sel", "1.0", "end")
    app.text.focus_set()
    app.update()
    app.text.event_generate("<Control-KeyPress>", keycode=VK_C, state=0x4)
    pump(app, 0.3)
    got_ctrl = os_clipboard_text()
    print("after_ctrl_c_binding:", repr(got_ctrl[:80]))
    ok_ctrl = got_ctrl == SAMPLE

    set_os_clipboard(app, "WIPE_BEFORE_KEYBD")
    app.text.focus_set()
    app.update()
    send_ctrl(VK_C)
    pump(app, 0.8)
    got_keybd = os_clipboard_text()
    print("after_keybd_ctrl_c:", repr(got_keybd[:80]))

    labels = [app._text_menu.entrycget(i, "label") for i in (0, 1)]
    print("context_menu:", labels)
    ok_menu = labels == ["Копировать", "Копировать всё"]

    app._text_menu.invoke(1)
    pump(app, 0.3)
    got_menu = os_clipboard_text()
    print("after_menu_copy_all:", repr(got_menu[:80]))
    ok_menu_copy = got_menu == SAMPLE

    app.destroy()
    if not ok_button:
        print("FAIL: «Копировать всё» did not put text on the Windows clipboard")
        return 1
    if not ok_ctrl:
        print("FAIL: Ctrl+C did not copy the recognized text")
        return 1
    if not ok_menu or not ok_menu_copy:
        print("FAIL: right-click copy menu did not copy the recognized text")
        return 1
    print("PASS: copy-all button, Ctrl+C, and context menu all copy recognized text")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
