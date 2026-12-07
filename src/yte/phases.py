"""Start/finish job phases so the UI log never jumps over a step."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime

ProgressFn = Callable[[str], None]
LogFn = Callable[[str], None]
ConfirmFn = Callable[[str, str], bool]
ChooseFn = Callable[[str, list[str]], int | None]


def stamp() -> str:
    return datetime.now().astimezone().strftime("%H:%M:%S")


@dataclass
class JobHooks:
    progress: ProgressFn = lambda _msg: None
    log: LogFn = lambda _msg: None
    confirm: ConfirmFn = lambda _title, _msg: True
    choose: ChooseFn = lambda _title, _options: 0
    collision: Callable | None = None

    def line(self, message: str) -> None:
        self.log(f"{stamp()}  {message}")

    def status(self, message: str) -> None:
        self.progress(message)
        self.line(message)


@contextmanager
def phase(hooks: JobHooks, title: str) -> Iterator[dict[str, str]]:
    """Log ▶ start then ✓ finish (or ✗ on error). Caller may set extra['detail']."""
    extra: dict[str, str] = {"detail": ""}
    hooks.line(f"▶ {title}")
    hooks.progress(title)
    started = time.monotonic()
    try:
        yield extra
    except Exception as exc:
        hooks.line(f"✗ {title} — {exc}")
        raise
    elapsed = time.monotonic() - started
    detail = (extra.get("detail") or "").strip()
    suffix = f" — {detail}" if detail else ""
    hooks.line(f"✓ {title}{suffix}  ({elapsed:.1f} с)")
    hooks.progress(f"{title} — готово")
