"""Background job: pick caption source, download, transcribe, save video."""

from __future__ import annotations

import shutil
import os
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from yte.errors import (
    Cancelled,
    ExtractorError,
    ModelDownloadError,
    NetworkFailure,
    NoSpeech,
    TrackDownloadFailed,
)
from yte.langs import base_lang, canonical_lang, display_lang
from yte.media import extract_audio_wav, inspect_video, move_finished, unique_path
from yte.models import (
    SOURCE_LABELS_TITLE,
    CaptionTrack,
    Cue,
    LanguageOption,
    TextResult,
    TrackKind,
    VideoInfo,
    VideoResult,
)
from yte.paths import model_dir, temp_root
from yte.phases import JobHooks, phase
from yte.subtitles import cues_to_text, parse_caption_file, suggest_txt_name, suggest_video_stem
from yte.transcribe import (
    MODEL_FULL_LABEL,
    MODEL_SIZE_LABEL,
    load_model,
    model_cached,
    transcribe_file,
)
from yte.youtube import download_audio, download_caption, download_video, fetch_info


@dataclass
class JobResult:
    text: TextResult | None = None
    video: VideoResult | None = None
    workdir: Path | None = None
    errors: list[str] = field(default_factory=list)


def _check(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise Cancelled()


def tracks_for_language(info: VideoInfo, lang: str | None) -> list[CaptionTrack]:
    if not lang:
        return []
    wanted = canonical_lang(lang).lower()
    ranked: list[CaptionTrack] = []
    for track in info.tracks:
        key = canonical_lang(track.lang).lower()
        if key == wanted or track.lang.lower() == lang.lower():
            ranked.append(track)
    order = {TrackKind.AUTHOR: 0, TrackKind.AUTO: 1, TrackKind.TRANSLATION: 2, TrackKind.UNKNOWN: 3}
    ranked.sort(key=lambda t: order.get(t.kind, 9))
    return ranked


def original_tracks(info: VideoInfo) -> list[CaptionTrack]:
    if info.original_lang:
        found = tracks_for_language(info, info.original_lang)
        # Do not treat translations of other languages as original ASR.
        found = [t for t in found if t.kind != TrackKind.TRANSLATION]
        if found:
            return found
    return []


def fallback_offer(info: VideoInfo, requested: str | None) -> tuple[str, str] | None:
    for track in [*original_tracks(info), *info.tracks]:
        if canonical_lang(track.lang).casefold() != canonical_lang(requested).casefold():
            return canonical_lang(track.lang), f"Получить {track.display_lang.lower()} текст"
    return None


def _text_from_cues(
    info: VideoInfo,
    cues: list[Cue],
    *,
    requested: str | None,
    result_lang: str | None,
    spoken: str | None,
    source: TrackKind,
) -> TextResult:
    text = cues_to_text(cues, collapse=True)
    lang_for_name = result_lang or requested or "und"
    return TextResult(
        title=info.title,
        video_id=info.video_id,
        requested_lang=requested,
        result_lang=result_lang,
        spoken_lang=spoken,
        source=source,
        source_label=SOURCE_LABELS_TITLE[source],
        text=text,
        cues=cues,
        txt_name=suggest_txt_name(info.title, info.video_id, lang_for_name),
    )


def try_download_track(
    info: VideoInfo,
    track: CaptionTrack,
    *,
    workdir: Path,
    cancel: threading.Event | None,
    hooks: JobHooks,
) -> TextResult:
    with phase(hooks, f"Скачивание субтитров ({track.display_lang}, {track.source_label})") as extra:
        path = download_caption(info, track, workdir=workdir, cancel=cancel)
        _check(cancel)
        if not path.is_file() or path.stat().st_size < 8:
            raise TrackDownloadFailed("Файл субтитров пуст.")
        extra["detail"] = path.name
    with phase(hooks, "Разбор дорожки и сборка текста") as extra:
        cues = parse_caption_file(path)
        text = cues_to_text(cues, collapse=True)
        if not text.strip():
            raise TrackDownloadFailed("В дорожке нет текста.")
        extra["detail"] = f"{len(cues)} фрагментов, {len(text)} знаков"
    spoken = info.original_lang
    result_lang = canonical_lang(track.lang)
    if track.kind == TrackKind.TRANSLATION:
        spoken = track.source_lang or spoken
    return _text_from_cues(
        info,
        cues,
        requested=result_lang,
        result_lang=result_lang,
        spoken=spoken,
        source=track.kind,
    )


def _pick_audio_format(info: VideoInfo, hooks: JobHooks) -> str | None:
    langs = {t.language for t in info.audio_tracks if t.language}
    originals = [t for t in info.audio_tracks if t.is_original]
    if originals:
        return originals[0].format_id
    if len(langs) <= 1:
        return None
    labels = [t.name for t in info.audio_tracks]
    index = hooks.choose("Несколько звуковых дорожек", labels)
    if index is None:
        raise Cancelled(stage="выбор дорожки")
    return info.audio_tracks[index].format_id


def run_transcribe(
    info: VideoInfo,
    *,
    workdir: Path,
    video_path: Path | None,
    cancel: threading.Event | None,
    hooks: JobHooks,
    local_only: bool | None = None,
) -> TextResult:
    _check(cancel)
    hooks.line(f"ASR: модель {MODEL_FULL_LABEL}")
    audio_path: Path
    if video_path and video_path.is_file():
        with phase(hooks, "Подготовка аудио из сохранённого видео") as extra:
            audio_path = extract_audio_wav(video_path, workdir / "from-video.wav", cancel=cancel)
            extra["detail"] = f"{audio_path.name}, {audio_path.stat().st_size} байт"
    else:
        with phase(hooks, "Скачивание аудио") as extra:
            fmt = _pick_audio_format(info, hooks)
            downloaded = download_audio(info, workdir=workdir, format_id=fmt, cancel=cancel)
            extra["detail"] = f"{downloaded.name}, {downloaded.stat().st_size} байт"
        with phase(hooks, "Подготовка WAV для распознавания") as extra:
            audio_path = extract_audio_wav(downloaded, workdir / "speech.wav", cancel=cancel)
            extra["detail"] = audio_path.name

    cached = model_cached()
    if local_only is None:
        local_only = cached
    if not cached:
        ok = hooks.confirm(
            "Загрузка модели распознавания",
            "Для распознавания речи будет загружена модель faster-whisper small "
            f"({MODEL_SIZE_LABEL}, {MODEL_FULL_LABEL}) в:\n{model_dir()}\n\n"
            "Модель сохраняется и больше не качается. Продолжить?",
        )
        if not ok:
            raise Cancelled(stage="загрузка модели")
        local_only = False
        load_title = f"Первая загрузка {MODEL_FULL_LABEL} ({MODEL_SIZE_LABEL})"
        load_detail = f"скачивание в {model_dir()}"
    else:
        load_title = f"Загрузка {MODEL_FULL_LABEL} из кеша"
        load_detail = str(model_dir())

    with phase(hooks, load_title) as extra:
        extra["detail"] = load_detail
        try:
            model = load_model(local_only=local_only)
        except Exception as exc:
            raise ModelDownloadError(str(exc)) from exc

    _check(cancel)

    def _cancel_check() -> bool:
        return bool(cancel is not None and cancel.is_set())

    with phase(hooks, f"Распознавание речи — {MODEL_FULL_LABEL}") as extra:
        try:
            cues, language, _prob = transcribe_file(
                audio_path,
                cancel_check=_cancel_check,
                local_only=local_only,
                model=model,
            )
        except NoSpeech:
            extra["detail"] = "речь не обнаружена"
            raise
        except Cancelled:
            raise
        except Exception as exc:
            raise ModelDownloadError(str(exc)) from exc
        extra["detail"] = f"язык {language or '?'}, {len(cues)} сегментов"

    with phase(hooks, "Сборка текста результата") as extra:
        result = _text_from_cues(
            info,
            cues,
            requested=info.original_lang,
            result_lang=language,
            spoken=language,
            source=TrackKind.LOCAL,
        )
        extra["detail"] = f"{len(result.text)} знаков"
        return result


def save_video_file(
    info: VideoInfo,
    dest_dir: Path,
    *,
    workdir: Path,
    cancel: threading.Event | None,
    hooks: JobHooks,
) -> VideoResult:
    with phase(hooks, "Скачивание видео (до 720p)") as extra:
        raw = download_video(info, workdir=workdir, cancel=cancel)
        extra["detail"] = raw.name
    _check(cancel)
    with phase(hooks, "Проверка видеофайла") as extra:
        inspected = inspect_video(raw, cancel=cancel)
        extra["detail"] = f"{inspected.container}, {inspected.duration or '?'} с"
    stem = suggest_video_stem(info.title, info.video_id)
    dest = dest_dir / f"{stem}.{inspected.container}"
    if dest.exists() and hooks.collision:
        chosen = hooks.collision(dest)
        if chosen is None:
            raise Cancelled(stage="сохранение видео")
        dest = chosen
    elif dest.exists():
        dest = unique_path(dest_dir, dest.name)
    final_path = move_finished(raw, dest)
    inspected.path = final_path
    inspected.note = final_path.suffix.lstrip(".").upper()
    return inspected


def get_text_for_option(
    info: VideoInfo,
    option: LanguageOption,
    *,
    workdir: Path,
    video_path: Path | None,
    cancel: threading.Event | None,
    hooks: JobHooks,
    allow_transcribe: bool = True,
) -> TextResult:
    requested = option.lang
    is_original = option.is_original or option.key == "original"
    with phase(hooks, "Проверка каталога субтитров") as extra:
        if option.kind == TrackKind.LOCAL:
            sequence = []
        elif is_original:
            sequence = [track for track in tracks_for_language(info, requested) if track.kind != TrackKind.TRANSLATION]
        else:
            sequence = tracks_for_language(info, requested)
        if sequence:
            extra["detail"] = ", ".join(f"{t.display_lang} · {t.source_label}" for t in sequence[:4])
        else:
            extra["detail"] = "подходящих субтитров нет — будет распознавание на ПК" if option.kind == TrackKind.LOCAL else "подходящих субтитров нет"

    last_error: Exception | None = None
    for track in sequence:
        try:
            return try_download_track(info, track, workdir=workdir, cancel=cancel, hooks=hooks)
        except Cancelled:
            raise
        except Exception as exc:
            last_error = exc
            hooks.line(f"Не удалось взять «{track.source_label}»: {exc}")
            continue

    if is_original and not sequence and allow_transcribe:
        hooks.line("Субтитров нет — переход к распознаванию на ПК")
        return run_transcribe(info, workdir=workdir, video_path=video_path, cancel=cancel, hooks=hooks)

    if is_original and sequence and allow_transcribe:
        ok = hooks.confirm(
            "Субтитры не скачались",
            "Каталог дорожек получен, но выбранную дорожку скачать не удалось.\n"
            "Перейти к распознаванию речи на ПК? Это дольше и требует модель.",
        )
        if ok:
            return run_transcribe(info, workdir=workdir, video_path=video_path, cancel=cancel, hooks=hooks)

    offer = fallback_offer(info, requested)
    requested_name = display_lang(requested) if requested else "выбранный язык"
    if offer:
        raise TrackDownloadFailed(
            f"Для языка «{requested_name}» текст недоступен"
            + (f": {last_error}" if last_error else ".")
            + f" Доступно: {offer[1]}.",
            fallback_label=offer[1],
            fallback_lang=offer[0],
        )
    if last_error:
        raise TrackDownloadFailed(str(last_error))
    raise TrackDownloadFailed(f"Для языка «{requested_name}» нет пригодных субтитров.")


def run_job(
    url: str,
    option: LanguageOption,
    *,
    save_video: bool,
    dest_dir: Path | None,
    info: VideoInfo | None = None,
    cancel: threading.Event | None = None,
    hooks: JobHooks | None = None,
    keep_workdir: bool = False,
    reuse_video: Path | None = None,
    existing_text: TextResult | None = None,
) -> JobResult:
    hooks = hooks or JobHooks()
    result = JobResult(text=existing_text)
    workdir = Path(tempfile.mkdtemp(prefix="job_", dir=str(temp_root())))
    result.workdir = workdir
    video_path = reuse_video
    try:
        if info is None:
            with phase(hooks, "Загрузка сведений и каталога субтитров") as extra:
                info = fetch_info(url, workdir=workdir, cancel=cancel)
                extra["detail"] = f"{info.title[:80]} · {max(0, len(info.options) - 1)} языков"
        _check(cancel)

        if save_video:
            if dest_dir is None:
                raise ExtractorError("Не выбрана папка для видео.", stage="сохранение видео", action="Выберите папку.")
            try:
                result.video = save_video_file(info, dest_dir, workdir=workdir, cancel=cancel, hooks=hooks)
                video_path = result.video.path
            except Cancelled:
                raise
            except Exception as exc:
                result.errors.append(f"Видео: {exc}")
                hooks.line(f"Видео не сохранено: {exc}; текст всё равно будет получен")
                hooks.progress("Видео не сохранено, текст всё равно будет получен")

        try:
            if result.text is None:
                result.text = get_text_for_option(
                    info,
                    option,
                    workdir=workdir,
                    video_path=video_path,
                    cancel=cancel,
                    hooks=hooks,
                )
        except Cancelled:
            raise
        except Exception as exc:
            result.errors.append(f"Текст: {exc}")
            if result.video is None:
                raise

        hooks.line("Готово")
        hooks.progress("Готово")
        return result
    except Cancelled:
        _cleanup_incomplete(workdir, result)
        raise
    finally:
        if not keep_workdir:
            _cleanup_workdir(workdir, keep=result.video.path if result.video else None)


def _cleanup_incomplete(workdir: Path, result: JobResult) -> None:
    for path in workdir.glob("*"):
        if result.video and path.resolve() == result.video.path.resolve():
            continue
        try:
            if path.is_file():
                path.unlink(missing_ok=True)
        except OSError:
            pass


def _cleanup_workdir(workdir: Path, keep: Path | None) -> None:
    try:
        if keep and keep.parent.resolve() == workdir.resolve():
            return
        shutil.rmtree(workdir, ignore_errors=True)
    except OSError:
        pass


def option_from_key(info: VideoInfo, key: str) -> LanguageOption:
    if key in {"original", "orig", ""}:
        return info.options[0]
    for item in info.options:
        if item.key == key or item.key == f"lang:{key}":
            return item
    return LanguageOption(key=f"lang:{key}", label=key, lang=key, kind=None, is_original=False)


def write_txt(result: TextResult, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        temporary.write_text(result.text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path
