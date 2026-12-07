"""Parse caption files and produce readable plain text."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from yte.models import Cue

TAG_RE = re.compile(r"<[^>]+>")
VTT_TS = re.compile(
    r"(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)
WORD_RE = re.compile(r"\S+")
GAP_PARAGRAPH_MS = 1800
OVERLAP_EPS_MS = 40


def unescape_text(value: str) -> str:
    text = html.unescape(TAG_RE.sub("", value or ""))
    text = text.replace("\u00a0", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def _ms(h: str | None, m: str, s: str, ms: str) -> int:
    hours = int(h or 0)
    return ((hours * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def parse_json3(data: dict | list | str | bytes) -> list[Cue]:
    if isinstance(data, (str, bytes)):
        payload = json.loads(data)
    else:
        payload = data
    events = payload.get("events") if isinstance(payload, dict) else payload
    cues: list[Cue] = []
    if not isinstance(events, list):
        return cues
    for event in events:
        if not isinstance(event, dict):
            continue
        segs = event.get("segs")
        if not segs:
            continue
        parts: list[str] = []
        for seg in segs:
            if not isinstance(seg, dict):
                continue
            piece = seg.get("utf8")
            if piece:
                parts.append(str(piece))
        raw = "".join(parts)
        if raw.strip() == "":
            continue
        text = unescape_text(raw.replace("\n", " "))
        if not text:
            continue
        start = int(event.get("tStartMs") or 0)
        duration = int(event.get("dDurationMs") or 0)
        end = start + duration if duration else start
        cues.append(Cue(start_ms=start, end_ms=max(end, start), text=text))
    cues.sort(key=lambda c: (c.start_ms, c.end_ms))
    return cues


def parse_vtt(text: str) -> list[Cue]:
    cues: list[Cue] = []
    body = text.replace("\r\n", "\n").replace("\r", "\n")
    chunks = re.split(r"\n\n+", body)
    for chunk in chunks:
        lines = [ln for ln in chunk.split("\n") if ln.strip() != ""]
        if not lines or lines[0].startswith("WEBVTT") or lines[0].startswith("NOTE") or lines[0].startswith("STYLE"):
            continue
        ts_index = 0
        match = None
        for i, line in enumerate(lines):
            match = VTT_TS.search(line)
            if match:
                ts_index = i
                break
        if not match:
            continue
        start = _ms(match.group(1), match.group(2), match.group(3), match.group(4))
        end = _ms(match.group(5), match.group(6), match.group(7), match.group(8))
        payload = " ".join(lines[ts_index + 1 :])
        cleaned = unescape_text(payload)
        if cleaned:
            cues.append(Cue(start_ms=start, end_ms=max(end, start), text=cleaned))
    cues.sort(key=lambda c: (c.start_ms, c.end_ms))
    return cues


def parse_srt(text: str) -> list[Cue]:
    cues: list[Cue] = []
    body = text.replace("\r\n", "\n").replace("\r", "\n")
    for chunk in re.split(r"\n\n+", body):
        lines = [ln for ln in chunk.split("\n") if ln.strip() != ""]
        if len(lines) < 2:
            continue
        ts_line = lines[0] if "-->" in lines[0] else (lines[1] if len(lines) > 1 else "")
        match = VTT_TS.search(ts_line.replace(",", "."))
        if not match:
            match = re.search(
                r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})",
                ts_line,
            )
            if not match:
                continue
            start = _ms(None, match.group(1), match.group(2), match.group(3)) if False else (
                (int(match.group(1)) * 3600 + int(match.group(2)) * 60 + int(match.group(3))) * 1000
                + int(match.group(4))
            )
            end = (
                (int(match.group(5)) * 3600 + int(match.group(6)) * 60 + int(match.group(7))) * 1000
                + int(match.group(8))
            )
        else:
            start = _ms(match.group(1), match.group(2), match.group(3), match.group(4))
            end = _ms(match.group(5), match.group(6), match.group(7), match.group(8))
        payload_lines = lines[1:] if "-->" in lines[0] else lines[2:]
        cleaned = unescape_text(" ".join(payload_lines))
        if cleaned:
            cues.append(Cue(start_ms=start, end_ms=max(end, start), text=cleaned))
    return cues


def parse_caption_file(path: Path) -> list[Cue]:
    suffix = path.suffix.lower()
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if suffix == ".json3" or suffix == ".json":
        return parse_json3(raw)
    if suffix == ".vtt" or suffix == ".webvtt":
        return parse_vtt(raw)
    if suffix == ".srt":
        return parse_srt(raw)
    stripped = raw.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return parse_json3(raw)
    if "WEBVTT" in stripped[:64]:
        return parse_vtt(raw)
    return parse_srt(raw)


def _norm_token(token: str) -> str:
    return re.sub(r"[^\w]+", "", token, flags=re.UNICODE).casefold()


def _tokens(text: str) -> list[str]:
    return WORD_RE.findall(text.strip())


def _restated_words(previous: list[str], cur_tokens: list[str]) -> int:
    # Only the tail can overlap. A rolling window can span an entire recording.
    prev_norm = [_norm_token(t) for t in previous[-len(cur_tokens):]]
    cur_norm = [_norm_token(t) for t in cur_tokens]
    max_n = min(len(prev_norm), len(cur_norm))
    for n in range(max_n, 0, -1):
        if cur_norm[:n] == prev_norm[-n:]:
            return n
    return 0


def collapse_rolling(cues: list[Cue]) -> list[Cue]:
    """Remove restated words only when the next cue overlaps the previous in time."""
    if not cues:
        return []
    ordered = sorted(cues, key=lambda c: (c.start_ms, c.end_ms))
    result: list[Cue] = []
    words: list[str] = []
    start = end = 0
    for cue in ordered:
        tokens = _tokens(cue.text)
        if not tokens:
            continue
        if words and cue.start_ms < end - OVERLAP_EPS_MS:
            words.extend(tokens[_restated_words(words, tokens):])
            end = max(end, cue.end_ms)
        else:
            if words:
                result.append(Cue(start, end, " ".join(words)))
            words = tokens
            start, end = cue.start_ms, cue.end_ms
    if words:
        result.append(Cue(start, end, " ".join(words)))
    return result


def cues_to_text(cues: list[Cue], *, collapse: bool = True) -> str:
    cleaned = collapse_rolling(cues) if collapse else cues
    cleaned = [c for c in cleaned if c.text]
    if not cleaned:
        return ""
    paragraphs: list[str] = []
    current: list[str] = [cleaned[0].text]
    last_end = cleaned[0].end_ms
    for cue in cleaned[1:]:
        gap = cue.start_ms - last_end
        if gap >= GAP_PARAGRAPH_MS:
            paragraphs.append(" ".join(current))
            current = [cue.text]
        else:
            current.append(cue.text)
        last_end = max(last_end, cue.end_ms)
    paragraphs.append(" ".join(current))
    return "\n\n".join(p.strip() for p in paragraphs if p.strip())


def sanitize_filename(name: str, *, max_len: int = 120) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = "video"
    return cleaned[:max_len].rstrip(" .")


def suggest_txt_name(title: str, video_id: str, lang_code: str | None) -> str:
    lang = (lang_code or "und").replace("/", "-")
    return f"{sanitize_filename(title)} [{video_id}].{lang}.txt"


def suggest_video_stem(title: str, video_id: str) -> str:
    return f"{sanitize_filename(title)} [{video_id}]"
