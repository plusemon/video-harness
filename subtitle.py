"""Convert timestamped bilingual JSON segments into a styled .ass subtitle file."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from caption_animations import compile_caption_animation_ass
from config import AppConfig, font_line_height


def format_ass_time(seconds: float) -> str:
    """Format seconds as ASS timestamp H:MM:SS.cc (centiseconds)."""
    clamped = max(0.0, seconds)
    hours = int(clamped // 3600)
    minutes = int((clamped % 3600) // 60)
    secs = int(clamped % 60)
    centis = int(round((clamped - int(clamped)) * 100))
    if centis >= 100:
        centis -= 100
        secs += 1
    if secs >= 60:
        secs -= 60
        minutes += 1
    if minutes >= 60:
        minutes -= 60
        hours += 1
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _escape_ass_text(text: str) -> str:
    """Strip TTS vocal tags and escape characters that conflict with ASS override tags."""
    text = re.sub(r"<[^>]*>", " ", text or "")
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", r"\N")
        .strip()
    )


MIN_WRAP_HALF_WIDTH = 100


def _caption_geometry(
    x: float,
    y: float,
    width: int,
    height: int,
    safe_margin: int,
) -> tuple[int, int, int]:
    """Return canvas-pixel anchor (x, y) and per-event ASS wrap margin.

    The event margin keeps wrapped lines inside the horizontal safe margins even
    when the caption is dragged away from the centre.
    """
    min_x = safe_margin + MIN_WRAP_HALF_WIDTH
    max_x = width - safe_margin - MIN_WRAP_HALF_WIDTH
    x_px = int(round(min(max(float(x) * width, min_x), max_x)))
    y_px = int(round(min(max(float(y) * height, 0.0), float(height))))
    half_width = max(
        MIN_WRAP_HALF_WIDTH,
        min(x_px - safe_margin, width - safe_margin - x_px),
    )
    margin = max(0, int(round((width / 2.0) - half_width)))
    return x_px, y_px, margin


def _alpha_tag(opacity: float) -> str:
    alpha = int(round((1.0 - min(max(float(opacity), 0.0), 1.0)) * 255))
    return rf"\alpha&H{alpha:02X}&"


def build_ass_subtitles(
    segments: list[dict[str, Any]],
    output_path: Path,
    config: AppConfig,
    show_secondary: bool = True,
) -> Path:
    """Generate an Advanced SubStation Alpha (.ass) file with dual-line styling."""
    v = config.video
    s = config.subtitle

    bn_x, bn_y, bn_margin = _caption_geometry(
        s.bengali_x, s.bengali_y, v.width, v.height, s.horizontal_margin
    )
    ur_x, ur_y, ur_margin = _caption_geometry(
        s.secondary_x, s.secondary_y, v.width, v.height, s.horizontal_margin
    )
    bn_fade = max(0, int(s.bengali_fade_ms))
    ur_fade = max(0, int(s.secondary_fade_ms))

    # libass treats Fontsize as the font's full line height, whereas the UI and
    # browser preview use em pixels. Compensate so both render the same size.
    bn_font_size = int(
        round(s.bengali_font_size * font_line_height(config.assets_dir, s.bengali_font))
    )
    ur_font_size = int(
        round(
            s.secondary_font_size
            * font_line_height(config.assets_dir, s.secondary_font)
        )
    )

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {v.width}\n"
        f"PlayResY: {v.height}\n"
        "WrapStyle: 1\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Secondary,{s.secondary_font},{ur_font_size},"
        f"{s.secondary_primary_color},&H000000FF,{s.secondary_outline_color},"
        f"{s.secondary_back_color},{s.secondary_bold},0,0,0,100,100,0,0,1,"
        f"{s.secondary_outline},{s.secondary_shadow},5,"
        f"{s.horizontal_margin},{s.horizontal_margin},0,1\n"
        f"Style: Bengali,{s.bengali_font},{bn_font_size},"
        f"{s.bengali_primary_color},&H000000FF,{s.bengali_outline_color},"
        f"{s.bengali_back_color},{s.bengali_bold},0,0,0,100,100,0,0,1,"
        f"{s.bengali_outline},{s.bengali_shadow},5,"
        f"{s.horizontal_margin},{s.horizontal_margin},0,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    events: list[str] = []
    show_urdu = show_secondary and s.secondary_show
    show_bengali = s.bengali_show

    for seg in segments:
        seg_start = float(seg["start"])
        seg_end = float(seg["end"])
        seg_ms = max(0.0, (seg_end - seg_start) * 1000.0)
        start_ts = format_ass_time(seg_start)
        end_ts = format_ass_time(seg_end)
        bengali_text = _escape_ass_text(str(seg.get("bengali", "")))
        urdu_text = _escape_ass_text(str(seg.get("urdu", "")))

        if show_urdu and urdu_text:
            ur_tags = compile_caption_animation_ass(
                preset_id=s.secondary_anim_preset,
                intensity=s.secondary_anim_intensity,
                exit_enabled=s.secondary_anim_exit,
                duration_ms=s.secondary_fade_ms,
                segment_ms=seg_ms,
                opacity=s.secondary_opacity,
                x=ur_x,
                y=ur_y,
            )
            events.append(
                f"Dialogue: 0,{start_ts},{end_ts},Secondary,,"
                f"{ur_margin},{ur_margin},0,,"
                rf"{{{ur_tags}}}{urdu_text}"
            )

        if show_bengali and bengali_text:
            bn_tags = compile_caption_animation_ass(
                preset_id=s.bengali_anim_preset,
                intensity=s.bengali_anim_intensity,
                exit_enabled=s.bengali_anim_exit,
                duration_ms=s.bengali_fade_ms,
                segment_ms=seg_ms,
                opacity=s.bengali_opacity,
                x=bn_x,
                y=bn_y,
            )
            events.append(
                f"Dialogue: 1,{start_ts},{end_ts},Bengali,,"
                f"{bn_margin},{bn_margin},0,,"
                rf"{{{bn_tags}}}{bengali_text}"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path
