"""Canonical speech-tag registry, parser and validation helpers.

The single source of truth is ``shared/speech_tags.json`` so the Python
backend and the Vue editor always expose exactly the same tag vocabulary and
metadata. Canonical syntax is angle brackets (``<tag>``), matching Gemini TTS;
square brackets (``[tag]``) are accepted on input when the content is a known
tag and are normalized to angle brackets.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REGISTRY_PATH = Path(__file__).resolve().parent / "shared" / "speech_tags.json"

TAG_BOUNDARY_CHARS = set(" \t\r\n.,;:!?।؛،…—–-()[]{}\"'“”‘’/<>")

_ANGLE_RE = re.compile(r"<([^<>]+)>")
_SQUARE_RE = re.compile(r"\[([^\[\]]+)\]")
_SPACE_DASH_RE = re.compile(r"[\s_-]+")


def _normalize_key(value: str) -> str:
    return _SPACE_DASH_RE.sub(" ", (value or "").strip().lower()).strip()


@lru_cache(maxsize=1)
def _registry_data() -> dict:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def category_list() -> list[dict[str, str]]:
    return [dict(item) for item in _registry_data().get("categories", [])]


def tag_registry() -> list[dict]:
    return [dict(item) for item in _registry_data().get("tags", [])]


@lru_cache(maxsize=1)
def _tag_metadata() -> dict[str, dict]:
    return {item["id"]: item for item in _registry_data().get("tags", [])}


@lru_cache(maxsize=1)
def _lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for item in _registry_data().get("tags", []):
        canonical = item["id"]
        lookup[_normalize_key(canonical)] = canonical
        for alias in item.get("aliases", []):
            lookup.setdefault(_normalize_key(alias), canonical)
    return lookup


@lru_cache(maxsize=1)
def allowed_speech_tags() -> tuple[str, ...]:
    return tuple(item["id"] for item in _registry_data().get("tags", []))


ALLOWED_SPEECH_TAGS = allowed_speech_tags()


def normalize_tag(value: str) -> str | None:
    """Return the canonical tag id for a raw tag body, or None if unknown."""
    return _lookup().get(_normalize_key(value))


def tag_metadata(tag: str) -> dict | None:
    canonical = normalize_tag(tag)
    return _tag_metadata().get(canonical) if canonical else None


def is_pause_tag(tag: str) -> bool:
    canonical = normalize_tag(tag)
    return canonical in ("short pause", "long pause")


def pause_seconds(tag: str) -> float:
    canonical = normalize_tag(tag)
    if canonical == "short pause":
        return 0.25
    if canonical == "long pause":
        return 0.7
    return 0.0


@dataclass(frozen=True)
class TagToken:
    start: int
    end: int
    raw: str
    normalized: str
    canonical: str | None
    bracket: str  # "<" or "["

    @property
    def known(self) -> bool:
        return self.canonical is not None


def iter_tag_tokens(text: str) -> list[TagToken]:
    """Find angle-bracket tokens and known square-bracket tags in text order.

    Unknown ``<foo>`` tokens are still returned (with ``canonical=None``) so
    validation can reject them. Unknown ``[foo]`` tokens are left alone because
    square brackets are ordinary punctuation in poetry.
    """
    tokens: list[TagToken] = []
    for match in _ANGLE_RE.finditer(text or ""):
        raw_body = match.group(1)
        normalized = _normalize_key(raw_body)
        tokens.append(
            TagToken(
                start=match.start(),
                end=match.end(),
                raw=raw_body,
                normalized=normalized,
                canonical=normalize_tag(raw_body),
                bracket="<",
            )
        )
    for match in _SQUARE_RE.finditer(text or ""):
        raw_body = match.group(1)
        canonical = normalize_tag(raw_body)
        if canonical is None:
            continue
        tokens.append(
            TagToken(
                start=match.start(),
                end=match.end(),
                raw=raw_body,
                normalized=_normalize_key(raw_body),
                canonical=canonical,
                bracket="[",
            )
        )
    tokens.sort(key=lambda token: token.start)
    return tokens


def has_speech_tags(text: str) -> bool:
    return bool(iter_tag_tokens(text or ""))


def extract_speech_tags(text: str) -> list[str]:
    """Canonical known tags in text order; unknown tags are omitted."""
    return [token.canonical for token in iter_tag_tokens(text) if token.canonical]


def canonicalize_speech_tags(text: str, *, drop_unknown_angle: bool = False) -> str:
    """Rewrite known tags to canonical ``<tag>`` and optionally drop bad tokens."""
    if not text:
        return text or ""
    tokens = iter_tag_tokens(text)
    if not tokens:
        return text
    out: list[str] = []
    cursor = 0
    for token in tokens:
        out.append(text[cursor : token.start])
        if token.canonical:
            out.append(f"<{token.canonical}>")
        elif token.bracket == "<" and drop_unknown_angle:
            out.append(" ")
        else:
            out.append(text[token.start : token.end])
        cursor = token.end
    out.append(text[cursor:])
    return "".join(out)


def strip_speech_tags(text: str) -> str:
    """Remove all known tags and unknown angle tokens, collapsing whitespace."""
    if not text:
        return ""
    value = text
    # Remove repeated passes so a malformed nested token cannot survive.
    for _ in range(3):
        tokens = iter_tag_tokens(value)
        if not tokens:
            break
        out: list[str] = []
        cursor = 0
        for token in tokens:
            if token.bracket == "[" and not token.known:
                continue
            out.append(value[cursor : token.start])
            out.append(" ")
            cursor = token.end
        out.append(value[cursor:])
        value = "".join(out)
    return re.sub(r"\s+", " ", value).strip()


def tag_visible_left(text: str, token: TagToken) -> str:
    return text[token.start - 1] if token.start > 0 else ""


def tag_visible_right(text: str, token: TagToken) -> str:
    return text[token.end] if token.end < len(text) else ""


def tag_boundary_issues(text: str) -> list[str]:
    """Find tags glued inside words or stacked directly next to each other."""
    issues: list[str] = []
    tokens = iter_tag_tokens(text or "")
    for pos, token in enumerate(tokens):
        name = token.canonical or token.normalized
        before = tag_visible_left(text, token)
        after = tag_visible_right(text, token)
        if (before and before not in TAG_BOUNDARY_CHARS) or (
            after and after not in TAG_BOUNDARY_CHARS
        ):
            issues.append(
                f"speech tag <{name}> must sit at a word or punctuation boundary, "
                f"not glued inside a word"
            )
        if pos > 0:
            previous = tokens[pos - 1]
            gap = text[previous.end : token.start]
            if not any(ch.isalnum() for ch in gap):
                prev_name = previous.canonical or previous.normalized
                issues.append(
                    f"speech tags <{prev_name}> and <{name}> are adjacent"
                )
    return issues


def tag_prompt_menu() -> str:
    """Compact categorized tag menu used inside the LLM prompt."""
    grouped: dict[str, list[str]] = {cat["id"]: [] for cat in category_list()}
    for item in tag_registry():
        grouped.setdefault(item["category"], []).append(
            f"<{item['id']}> ({item['when']})"
        )
    lines = []
    for cat in category_list():
        entries = grouped.get(cat["id"]) or []
        if entries:
            lines.append(f"- {cat['label']}: " + "; ".join(entries))
    return "\n".join(lines)


def public_registry() -> dict:
    """JSON-serializable payload for the frontend."""
    return {
        "version": _registry_data().get("version", 1),
        "categories": category_list(),
        "tags": tag_registry(),
    }
