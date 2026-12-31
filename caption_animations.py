"""Caption animation presets shared by the Studio preview and the ASS renderer.

The preset catalog lives in ``shared/caption_animations.json`` so the browser
preview and the Python render compiler always animate the same keyframes.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).resolve().parent / "shared" / "caption_animations.json"

DEFAULT_CAPTION_ANIMATION = "fade"
CAPTION_ANIMATION_FALLBACK = "fade"

# Keep at least 20% of a segment as a readable hold. Enter/exit durations are
# scaled down proportionally when a caption is too short for both.
MAX_ANIMATION_SHARE = 0.8


@lru_cache(maxsize=1)
def _load_catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def caption_animation_catalog() -> list[dict[str, Any]]:
    return copy.deepcopy(_load_catalog().get("presets", []))


def caption_animation_ids() -> tuple[str, ...]:
    return tuple(str(item["id"]) for item in _load_catalog().get("presets", []))


def caption_animation_catalog_public() -> list[dict[str, Any]]:
    """Copy of the catalog safe to send to the browser."""
    return caption_animation_catalog()


def get_caption_animation(preset_id: str | None) -> dict[str, Any]:
    """Return the requested preset, falling back to Fade for unknown ids."""
    wanted = (preset_id or "").strip().lower()
    presets = _load_catalog().get("presets", [])
    for item in presets:
        if item["id"] == wanted:
            return item
    for item in presets:
        if item["id"] == CAPTION_ANIMATION_FALLBACK:
            return item
    return presets[0]


def resolve_caption_animation(preset_id: str | None) -> str:
    return str(get_caption_animation(preset_id)["id"])


def caption_animation_defaults(preset_id: str | None) -> tuple[int, float]:
    preset = get_caption_animation(preset_id)
    duration = int(preset.get("default_duration_ms", 300))
    intensity = float(preset.get("default_intensity", 0.6))
    return max(0, min(2000, duration)), max(0.0, min(1.0, intensity))


def clamp_caption_animation_intensity(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.6
    return max(0.0, min(1.0, number))


def caption_animation_durations(
    enter_ms: int, exit_ms: int, segment_ms: int
) -> tuple[int, int]:
    """Scale enter/exit durations so a short caption keeps a readable hold."""
    segment_ms = max(0, int(round(segment_ms)))
    enter_ms = max(0, int(round(enter_ms)))
    exit_ms = max(0, int(round(exit_ms)))
    total = enter_ms + exit_ms
    if segment_ms <= 0 or total <= 0:
        return 0, 0
    budget = segment_ms * MAX_ANIMATION_SHARE
    if total <= budget:
        return enter_ms, exit_ms
    scale = budget / total
    return int(round(enter_ms * scale)), int(round(exit_ms * scale))


def _alpha(opacity: float) -> int:
    return int(round((1.0 - min(max(opacity, 0.0), 1.0)) * 255))


def _ass_alpha(opacity: float) -> str:
    return rf"\alpha&H{_alpha(opacity):02X}&"


def _scaled_delta(value: float, intensity: float) -> float:
    return float(value) * intensity


def _scaled_scale(value: float | None, intensity: float) -> float:
    if value is None:
        return 1.0
    return 1.0 + (float(value) - 1.0) * intensity


def _scaled_blur(value: float | None, intensity: float) -> float:
    return max(0.0, float(value or 0.0) * intensity)


def _fmt_px(value: float) -> str:
    # ASS positions are integers in canvas pixels.
    return str(int(round(value)))


def _track_value(
    keyframe: dict[str, Any], key: str, default: float, intensity: float
) -> float:
    if key == "opacity":
        return min(max(float(keyframe.get("opacity", default)), 0.0), 1.0)
    if key in {"dx", "dy"}:
        return _scaled_delta(float(keyframe.get(key, 0.0)), intensity)
    if key == "scale":
        return _scaled_scale(keyframe.get("scale"), intensity)
    if key == "blur":
        return _scaled_blur(keyframe.get("blur"), intensity)
    return float(keyframe.get(key, default))


def _transition_tags(
    start_kf: dict[str, Any],
    end_kf: dict[str, Any],
    start_ms: int,
    end_ms: int,
    intensity: float,
    base_opacity: float = 1.0,
) -> list[str]:
    if end_ms <= start_ms:
        return []
    changes: list[str] = []
    for key, default in (("opacity", 1.0), ("scale", 1.0), ("blur", 0.0)):
        start = _track_value(start_kf, key, default, intensity)
        end = _track_value(end_kf, key, default, intensity)
        if abs(start - end) < 1e-6:
            continue
        if key == "opacity":
            changes.append(_ass_alpha(end * base_opacity))
        elif key == "scale":
            pct = int(round(end * 100))
            changes.append(rf"\fscx{pct}\fscy{pct}")
        else:
            changes.append(rf"\blur{end:.2f}")
    if not changes:
        return []
    return [rf"\t({int(start_ms)},{int(end_ms)},1,{''.join(changes)})"]


def compile_caption_animation_ass(
    *,
    preset_id: str | None,
    intensity: float,
    exit_enabled: bool,
    duration_ms: int,
    segment_ms: int,
    opacity: float,
    x: float,
    y: float,
) -> str:
    """Return the ASS override tags (without braces) for one caption event.

    Fade keeps using ``\\fad`` for backwards compatibility with existing
    renders. All other presets animate ``\\alpha``, scale, blur and position
    through ``\\t`` and ``\\move`` so preview and render follow the same
    keyframes.
    """
    preset = get_caption_animation(preset_id)
    intensity = clamp_caption_animation_intensity(intensity)
    base_opacity = min(max(float(opacity), 0.0), 1.0)
    enter_track = list(preset.get("enter") or [])
    exit_track = (
        list(preset.get("exit") or [])
        if exit_enabled and preset.get("supports_exit", False)
        else []
    )

    enter_ms = max(0, int(duration_ms)) if enter_track else 0
    exit_ms = max(0, int(duration_ms)) if exit_track else 0
    enter_ms, exit_ms = caption_animation_durations(enter_ms, exit_ms, segment_ms)

    if not enter_track and not exit_track:
        return rf"{_ass_alpha(base_opacity)}\an5\pos({_fmt_px(x)},{_fmt_px(y)})"

    # Classic fade: preserve the established \fad(300,300) output.
    if preset["id"] == "fade":
        return (
            rf"\fad({enter_ms},{exit_ms})"
            rf"{_ass_alpha(base_opacity)}"
            rf"\an5\pos({_fmt_px(x)},{_fmt_px(y)})"
        )

    first = enter_track[0] if enter_track else exit_track[0]
    last_enter = enter_track[-1] if enter_track else first

    initial_opacity = _track_value(first, "opacity", 1.0, intensity)
    initial_scale = _track_value(first, "scale", 1.0, intensity)
    initial_blur = _track_value(first, "blur", 0.0, intensity)

    tags: list[str] = [_ass_alpha(base_opacity * initial_opacity)]
    tags.append(r"\an5")

    # Position: use \move for enter movement (the only phase with dx/dy).
    dx0 = _track_value(first, "dx", 0.0, intensity) if enter_track else 0.0
    dy0 = _track_value(first, "dy", 0.0, intensity) if enter_track else 0.0
    dx1 = _track_value(last_enter, "dx", 0.0, intensity) if enter_track else 0.0
    dy1 = _track_value(last_enter, "dy", 0.0, intensity) if enter_track else 0.0
    if enter_track and enter_ms > 0 and (abs(dx0) > 0.01 or abs(dy0) > 0.01):
        tags.append(
            rf"\move({_fmt_px(x + dx0)},{_fmt_px(y + dy0)},"
            rf"{_fmt_px(x + dx1)},{_fmt_px(y + dy1)},0,{enter_ms})"
        )
    else:
        tags.append(rf"\pos({_fmt_px(x)},{_fmt_px(y)})")

    if abs(initial_scale - 1.0) > 1e-6:
        pct = int(round(initial_scale * 100))
        tags.append(rf"\fscx{pct}\fscy{pct}")
    if initial_blur > 0.01:
        tags.append(rf"\blur{initial_blur:.2f}")

    if enter_track and enter_ms > 0:
        tags.extend(
            _transition_tags(
                first, last_enter, 0, enter_ms, intensity, base_opacity
            )
        )

    if exit_track and exit_ms > 0:
        start_ms = max(0, segment_ms - exit_ms)
        # Exit transforms only animate alpha/scale/blur (no movement).
        tags.extend(
            _transition_tags(
                exit_track[0],
                exit_track[-1],
                start_ms,
                segment_ms,
                intensity,
                base_opacity,
            )
        )

    return "".join(tags)
