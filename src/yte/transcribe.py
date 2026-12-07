"""Local speech recognition with faster-whisper small, CPU INT8."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from yte.errors import Cancelled, ModelDownloadError, NoSpeech
from yte.models import Cue
from yte.paths import model_dir

MODEL_NAME = "small"
COMPUTE_TYPE = "int8"
DEVICE = "cpu"
MODEL_ID = "faster-whisper small"
MODEL_DEVICE_LABEL = "CPU INT8"
MODEL_FULL_LABEL = f"{MODEL_ID}, {MODEL_DEVICE_LABEL}"
# Approximate download of Systran/faster-whisper-small.
MODEL_SIZE_LABEL = "около 500 МБ"


def model_cached(root: Path | None = None) -> bool:
    base = root or model_dir()
    markers = (
        "model.bin",
        "model.safetensors",
        "config.json",
    )
    if not base.exists():
        return False
    for marker in markers:
        if any(base.rglob(marker)):
            # config.json alone is not enough; require weights
            if marker == "config.json":
                continue
            return True
    # huggingface snapshot layout
    for path in base.rglob("*"):
        if path.is_file() and path.name in {"model.bin", "model.safetensors"}:
            return True
    return False


def load_model(root: Path | None = None, *, local_only: bool = False):
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise ModelDownloadError("Не установлен пакет faster-whisper.") from exc
    try:
        return WhisperModel(
            MODEL_NAME,
            device=DEVICE,
            compute_type=COMPUTE_TYPE,
            download_root=str(root or model_dir()),
            local_files_only=local_only,
        )
    except Exception as exc:
        if local_only:
            raise
        raise ModelDownloadError(str(exc)) from exc


def transcribe_file(
    audio_path: Path,
    *,
    model_root: Path | None = None,
    cancel_check=None,
    local_only: bool = False,
    model=None,
) -> tuple[list[Cue], str | None, float | None]:
    if model is None:
        model = load_model(model_root, local_only=local_only)
    try:
        segments, info = model.transcribe(
            str(audio_path),
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            condition_on_previous_text=False,
        )
    except Exception as exc:
        raise ModelDownloadError(str(exc)) from exc

    cues: list[Cue] = []
    for segment in segments:
        if cancel_check is not None and cancel_check():
            raise Cancelled(stage="распознавание")
        text = (segment.text or "").strip()
        if not text:
            continue
        start_ms = int(round(float(segment.start or 0) * 1000))
        end_ms = int(round(float(segment.end or 0) * 1000))
        cues.append(Cue(start_ms=start_ms, end_ms=max(end_ms, start_ms), text=text))

    duration_after_vad = getattr(info, "duration_after_vad", None)
    language = getattr(info, "language", None)
    if not cues or (duration_after_vad is not None and duration_after_vad <= 0.05):
        raise NoSpeech()
    return cues, language, getattr(info, "language_probability", None)


def write_result_json(path: Path, cues: list[Cue], language: str | None, probability: float | None) -> None:
    payload = {
        "language": language,
        "language_probability": probability,
        "cues": [{"start_ms": c.start_ms, "end_ms": c.end_ms, "text": c.text} for c in cues],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def transcribe_cli(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="yte --transcribe")
    parser.add_argument("--audio", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model-dir", default=str(model_dir()))
    parser.add_argument("--local-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        cues, language, probability = transcribe_file(
            Path(args.audio),
            model_root=Path(args.model_dir),
            local_only=args.local_only,
        )
        write_result_json(Path(args.out), cues, language, probability)
        return 0
    except NoSpeech:
        Path(args.out).write_text(json.dumps({"error": "no_speech"}), encoding="utf-8")
        return 2
    except Exception as exc:
        Path(args.out).write_text(json.dumps({"error": str(exc)}), encoding="utf-8")
        return 1


if __name__ == "__main__":
    sys.exit(transcribe_cli())
