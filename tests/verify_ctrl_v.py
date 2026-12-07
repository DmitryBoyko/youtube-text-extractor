"""Send a real Ctrl+V on Windows and check that the URL field receives clipboard text."""

from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import tkinter as tk  # noqa: E402

from yte.app import ExtractorApp  # noqa: E402

VK_CONTROL = 0x11
VK_V = 0x56
KEYEVENTF_KEYUP = 0x0002
TOKEN = "CTRLV_PROOF_https://example.test/v/abc"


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
    app.url_entry.delete(0, "end")
    app.clipboard_clear()
    app.clipboard_append(TOKEN)
    app.update()
    def _trace(event: tk.Event) -> None:
        print(
            f"keypress widget={event.widget.winfo_class()} keysym={event.keysym!r} "
            f"keycode={event.keycode} state={event.state}",
            flush=True,
        )

    app.url_entry.bind("<KeyPress>", _trace, add="+")
    app.url_entry.focus_set()
    app.update()
    send_ctrl(VK_V)
    pump(app, 0.8)
    got = app.url_var.get()
    print("url_after_ctrl_v:", repr(got))
    ok_url = TOKEN in got
    # Combobox (language search)
    app.lang_combo.configure(state="normal")
    app.lang_combo.set("")
    app.lang_combo.focus_set()
    app.update()
    send_ctrl(VK_V)
    pump(app, 0.6)
    got_combo = app.lang_var.get()
    print("combo_after_ctrl_v:", repr(got_combo))
    ok_combo = TOKEN in got_combo
    app.destroy()
    if not ok_url:
        print("FAIL: URL field did not receive clipboard text from Control+V")
        return 1
    if not ok_combo:
        print("FAIL: language field did not receive clipboard text from Control+V")
        return 1
    print("PASS: Control+V inserted clipboard text into URL and language fields")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
