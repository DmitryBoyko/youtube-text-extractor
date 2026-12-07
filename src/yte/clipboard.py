"""Ctrl+C/X/V/A for Tk widgets on Windows.

Tk's default Control-v often never fires on Windows ttk.Entry, and with a
non-English layout the keysym is not ``v``. Dispatch Control-KeyPress by
virtual-key code (VK_V=86) so Ctrl+V pastes regardless of layout.
Tk clipboard_append alone often does not reach the Windows clipboard; we
also write CF_UNICODETEXT via Win32.
"""

from __future__ import annotations

import sys
import time
import tkinter as tk

VK_A = 0x41
VK_C = 0x43
VK_V = 0x56
VK_X = 0x58
CONTROL_MASK = 0x4
ALT_MASK = 0x20000
CLASSES = ("Entry", "TEntry", "TCombobox", "Text")
_DEBOUNCE_S = 0.08
_last_paste: dict[str, float] = {}


def widget_kind(widget: tk.Misc) -> str:
    if isinstance(widget, tk.Text):
        return "text"
    try:
        cls = widget.winfo_class()
    except tk.TclError:
        return ""
    if cls in {"Entry", "TEntry", "TCombobox"}:
        return "entry"
    return ""


def is_editable(widget: tk.Misc) -> bool:
    if getattr(widget, "_yte_readonly", False):
        return False
    try:
        state = str(widget.cget("state"))
    except tk.TclError:
        return True
    return state not in {"disabled", "readonly"}


def clipboard_text(widget: tk.Misc) -> str:
    for type_name in (None, "STRING", "UTF8_STRING"):
        try:
            if type_name:
                value = widget.clipboard_get(type=type_name)
            else:
                value = widget.clipboard_get()
        except tk.TclError:
            continue
        if value:
            return str(value)
    if sys.platform == "win32":
        return os_clipboard_text()
    return ""


def set_os_clipboard(widget: tk.Misc, text: str) -> None:
    """Put text on the OS clipboard so Ctrl+V works in other programs."""
    if sys.platform == "win32":
        _win_set_clipboard(text, _hwnd(widget))
        return
    try:
        widget.clipboard_clear()
        widget.clipboard_append(text)
        widget.update_idletasks()
    except tk.TclError:
        pass


def _hwnd(widget: tk.Misc) -> int:
    try:
        widget.update_idletasks()
        return int(widget.winfo_id())
    except (tk.TclError, ValueError, TypeError):
        return 0


def _win32() -> tuple:
    import ctypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    return ctypes, user32, kernel32


def _open_clipboard(user32, hwnd: int) -> bool:
    for _ in range(25):
        if user32.OpenClipboard(hwnd or None):
            return True
        time.sleep(0.02)
    return False


def _win_set_clipboard(text: str, hwnd: int = 0) -> None:
    ctypes, user32, kernel32 = _win32()
    cf_unicodetext = 13
    gmem_moveable = 0x0002
    win_text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    payload = win_text.encode("utf-16-le") + b"\x00\x00"
    if not _open_clipboard(user32, hwnd):
        return
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(gmem_moveable, len(payload))
        if not handle:
            return
        locked = kernel32.GlobalLock(handle)
        if not locked:
            kernel32.GlobalFree(handle)
            return
        ctypes.memmove(locked, payload, len(payload))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(cf_unicodetext, handle):
            kernel32.GlobalFree(handle)
    finally:
        user32.CloseClipboard()


def get_os_clipboard() -> str:
    """Read Unicode text from the OS clipboard (Windows CF_UNICODETEXT)."""
    if sys.platform != "win32":
        return ""
    ctypes, user32, kernel32 = _win32()
    cf_unicodetext = 13
    if not _open_clipboard(user32, 0):
        return ""
    try:
        handle = user32.GetClipboardData(cf_unicodetext)
        if not handle:
            return ""
        locked = kernel32.GlobalLock(handle)
        if not locked:
            return ""
        try:
            return ctypes.wstring_at(locked)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def os_clipboard_text() -> str:
    return get_os_clipboard().replace("\r\n", "\n")


def widget_text(widget: tk.Misc) -> str:
    kind = widget_kind(widget)
    if kind == "text":
        return widget.get("1.0", "end-1c")
    if kind == "entry":
        return widget.get()
    return ""


def selected_text(widget: tk.Misc) -> str:
    try:
        return widget.get("sel.first", "sel.last")
    except tk.TclError:
        return ""


def paste_into(widget: tk.Misc) -> bool:
    if widget_kind(widget) == "" or not is_editable(widget):
        return False
    text = clipboard_text(widget)
    if text == "":
        return False
    key = str(widget)
    now = time.monotonic()
    if now - _last_paste.get(key, 0.0) < _DEBOUNCE_S:
        return False
    _last_paste[key] = now
    try:
        widget.delete("sel.first", "sel.last")
    except tk.TclError:
        pass
    widget.insert("insert", text)
    return True


def copy_from(widget: tk.Misc, *, all_if_empty: bool = True) -> bool:
    if widget_kind(widget) == "":
        return False
    selected = selected_text(widget)
    if selected == "" and all_if_empty:
        selected = widget_text(widget)
    if selected == "":
        return False
    set_os_clipboard(widget, selected)
    return True


def copy_all_from(widget: tk.Misc) -> bool:
    text = widget_text(widget)
    if text == "":
        return False
    set_os_clipboard(widget, text)
    return True


def cut_from(widget: tk.Misc) -> bool:
    copied = copy_from(widget, all_if_empty=False)
    if not copied or not is_editable(widget):
        return copied
    try:
        widget.delete("sel.first", "sel.last")
    except tk.TclError:
        return copied
    return True


def select_all(widget: tk.Misc) -> bool:
    kind = widget_kind(widget)
    if kind == "text":
        widget.tag_add("sel", "1.0", "end-1c")
        widget.mark_set("insert", "end-1c")
        widget.see("insert")
        return True
    if kind == "entry":
        widget.select_range(0, "end")
        widget.icursor("end")
        return True
    return False


def on_control_key(event: tk.Event) -> str | None:
    widget = event.widget
    if widget_kind(widget) == "":
        return None
    state = int(getattr(event, "state", 0) or 0)
    if not (state & CONTROL_MASK):
        return None
    if state & ALT_MASK:
        return None
    code = int(getattr(event, "keycode", 0) or 0)
    if code == VK_V:
        paste_into(widget)
        return "break"
    if code == VK_C:
        copy_from(widget)
        return "break"
    if code == VK_X:
        cut_from(widget)
        return "break"
    if code == VK_A:
        select_all(widget)
        return "break"
    return None


def _break_paste(event: tk.Event) -> str:
    paste_into(event.widget)
    return "break"


def _break_copy(event: tk.Event) -> str:
    copy_from(event.widget)
    return "break"


def _break_cut(event: tk.Event) -> str:
    cut_from(event.widget)
    return "break"


def _break_select(event: tk.Event) -> str:
    select_all(event.widget)
    return "break"


def install_clipboard_shortcuts(root: tk.Misc) -> None:
    for cls in CLASSES:
        root.bind_class(cls, "<Control-KeyPress>", on_control_key)
        # Replace default virtual events so they cannot double-insert.
        root.bind_class(cls, "<<Paste>>", _break_paste)
        root.bind_class(cls, "<<Copy>>", _break_copy)
        root.bind_class(cls, "<<Cut>>", _break_cut)
        root.bind_class(cls, "<<SelectAll>>", _break_select)
