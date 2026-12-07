"""Typed errors shown in the UI by stage and available action."""

from __future__ import annotations


class ExtractorError(Exception):
    def __init__(self, message: str, *, stage: str, action: str | None = None) -> None:
        super().__init__(message)
        self.stage = stage
        self.action = action


class Cancelled(ExtractorError):
    def __init__(self, stage: str = "операция") -> None:
        super().__init__("Операция отменена.", stage=stage, action="Можно повторить запрос.")


class VideoUnavailable(ExtractorError):
    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message or "Ролик недоступен.",
            stage="загрузка сведений",
            action="Проверьте ссылку или откройте ролик в браузере.",
        )


class YoutubeRestricted(ExtractorError):
    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message or "YouTube временно ограничил доступ.",
            stage="запрос к YouTube",
            action="Подождите и нажмите «Повторить».",
        )


class NetworkFailure(ExtractorError):
    def __init__(self, message: str | None = None, *, stage: str = "сеть") -> None:
        super().__init__(
            message or "Нет сети или запрос оборвался.",
            stage=stage,
            action="Проверьте подключение и нажмите «Повторить».",
        )


class ModelDownloadError(ExtractorError):
    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message or "Не удалось загрузить модель распознавания.",
            stage="загрузка модели",
            action="Проверьте сеть и место на диске, затем повторите.",
        )


class DiskFull(ExtractorError):
    def __init__(self, message: str | None = None, *, stage: str = "запись файла") -> None:
        super().__init__(
            message or "Недостаточно места на диске.",
            stage=stage,
            action="Освободите место и повторите сохранение.",
        )


class NoSpeech(ExtractorError):
    def __init__(self) -> None:
        super().__init__(
            "Речь не обнаружена.",
            stage="распознавание",
            action="Выберите другой ролик или дорожку.",
        )


class TrackDownloadFailed(ExtractorError):
    def __init__(
        self,
        message: str,
        *,
        fallback_label: str | None = None,
        fallback_lang: str | None = None,
    ) -> None:
        super().__init__(
            message,
            stage="скачивание субтитров",
            action="Выберите доступный язык или повторите запрос.",
        )
        self.fallback_label = fallback_label
        self.fallback_lang = fallback_lang


class NeedUserChoice(ExtractorError):
    """Raised when the worker needs a UI decision; not shown as a hard failure."""

    def __init__(self, message: str, *, kind: str, payload: dict | None = None) -> None:
        super().__init__(message, stage="выбор", action=None)
        self.kind = kind
        self.payload = payload or {}
