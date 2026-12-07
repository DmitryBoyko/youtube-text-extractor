from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class TrackKind(str, Enum):
    AUTHOR = "author"
    AUTO = "auto"
    TRANSLATION = "translation"
    UNKNOWN = "unknown"
    LOCAL = "local"


SOURCE_LABELS = {
    TrackKind.AUTHOR: "субтитры автора",
    TrackKind.AUTO: "автосубтитры YouTube",
    TrackKind.TRANSLATION: "автоперевод YouTube",
    TrackKind.UNKNOWN: "субтитры YouTube",
    TrackKind.LOCAL: "распознано на ПК",
}

SOURCE_LABELS_TITLE = {
    TrackKind.AUTHOR: "Субтитры автора",
    TrackKind.AUTO: "Автосубтитры YouTube",
    TrackKind.TRANSLATION: "Автоперевод YouTube",
    TrackKind.UNKNOWN: "Субтитры YouTube",
    TrackKind.LOCAL: "Распознано на ПК",
}

KIND_RANK = {
    TrackKind.AUTHOR: 0,
    TrackKind.AUTO: 1,
    TrackKind.TRANSLATION: 2,
    TrackKind.UNKNOWN: 3,
    TrackKind.LOCAL: 4,
}


@dataclass(frozen=True)
class Cue:
    start_ms: int
    end_ms: int
    text: str


@dataclass
class CaptionFormat:
    ext: str
    url: str | None = None
    name: str | None = None
    tlang: str | None = None
    source_lang: str | None = None
    kind_query: str | None = None


@dataclass
class CaptionTrack:
    lang: str
    display_lang: str
    kind: TrackKind
    formats: list[CaptionFormat] = field(default_factory=list)
    source_lang: str | None = None
    youtube_name: str | None = None

    @property
    def source_label(self) -> str:
        return SOURCE_LABELS.get(self.kind, SOURCE_LABELS[TrackKind.UNKNOWN])

    @property
    def list_label(self) -> str:
        return f"{self.display_lang} · {self.source_label}"


@dataclass
class AudioTrack:
    format_id: str
    language: str | None
    name: str
    note: str | None = None
    is_original: bool = False


@dataclass
class LanguageOption:
    key: str
    label: str
    lang: str | None
    kind: TrackKind | None
    is_original: bool = False
    track: CaptionTrack | None = None


@dataclass
class VideoInfo:
    video_id: str
    title: str
    url: str
    webpage_url: str
    duration: float | None
    original_lang: str | None
    original_lang_name: str | None
    tracks: list[CaptionTrack]
    options: list[LanguageOption]
    audio_tracks: list[AudioTrack]
    info_json_path: Path | None = None
    ytdlp_version: str | None = None


@dataclass
class TextResult:
    title: str
    video_id: str
    requested_lang: str | None
    result_lang: str | None
    spoken_lang: str | None
    source: TrackKind
    source_label: str
    text: str
    cues: list[Cue] = field(default_factory=list)
    txt_name: str = ""


@dataclass
class VideoResult:
    path: Path
    container: str
    duration: float | None
    has_audio: bool
    has_video: bool
    note: str = ""
