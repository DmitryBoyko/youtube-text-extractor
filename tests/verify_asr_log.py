"""Run ASR on this PC and check the Журнал tab lists every phase start/finish."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from yte.app import ExtractorApp  # noqa: E402
from yte.jobs import get_text_for_option  # noqa: E402
from yte.paths import temp_root  # noqa: E402
from yte.phases import JobHooks  # noqa: E402
from yte.youtube import fetch_info  # noqa: E402

ZOO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
VIDEO = ROOT / "samples" / "Me at the zoo [jNQXAC9IVRw].mp4"

REQUIRED = (
    "Проверка каталога субтитров",
    "faster-whisper small",
    "CPU INT8",
    "кеш",
    "Распознавание речи",
    "Сборка текста результата",
)


def _has_start_finish(log: str, title: str) -> bool:
    return f"▶ {title}" in log and f"✓ {title}" in log


def main() -> int:
    if not VIDEO.is_file():
        print("FAIL: missing", VIDEO)
        return 2
    lines: list[str] = []
    hooks = JobHooks(log=lines.append, progress=lambda m: print("status:", m, flush=True), confirm=lambda t, m: True)
    info = fetch_info(ZOO, workdir=temp_root() / "verify_asr")
    original = info.options[0]
    print("original option:", original.label, original.kind)
    get_text_for_option(
        info,
        original,
        workdir=temp_root() / "verify_asr_job",
        video_path=VIDEO,
        cancel=None,
        hooks=hooks,
    )
    captured = "\n".join(lines)
    print("--- captured log ---")
    print(captured)
    missing = [item for item in REQUIRED if item.casefold() not in captured.casefold()]
    if missing:
        print("FAIL missing in job log:", missing)
        return 1
    if not _has_start_finish(captured, "Проверка каталога субтитров"):
        print("FAIL: caption probe did not log start and finish")
        return 1
    if "▶ Распознавание речи" not in captured or "✓ Распознавание речи" not in captured:
        print("FAIL: transcribe did not log start and finish")
        return 1

    app = ExtractorApp()
    app.update()
    app._apply_info(info)
    app.current_url = ZOO
    app.last_video_path = VIDEO
    app.last_video_id = info.video_id
    app.lang_var.set(app.all_labels[0])
    app._get_text()
    deadline = time.monotonic() + 180
    while app.busy and time.monotonic() < deadline:
        app.update()
        time.sleep(0.05)
    app.update()
    ui_log = app.log_text.get("1.0", "end")
    print("--- UI Журнал tab ---")
    print(ui_log)
    selected = app.notebook.tab(app.notebook.select(), "text")
    print("selected tab after job:", selected)
    ui_missing = [item for item in REQUIRED if item.casefold() not in ui_log.casefold()]
    app.destroy()
    if ui_missing:
        print("FAIL missing in UI log tab:", ui_missing)
        return 1
    if "▶ Распознавание речи" not in ui_log or "✓ Распознавание речи" not in ui_log:
        print("FAIL: UI log skipped transcribe start/finish")
        return 1
    print("PASS: ASR log tab contains every required phase with start and finish")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
