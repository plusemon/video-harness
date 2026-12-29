"""Convert timestamped bilingual JSON segments into a styled .ass subtitle file."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from config import AppConfig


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


def build_ass_subtitles(
    segments: list[dict[str, Any]],
    output_path: Path,
    config: AppConfig,
    show_secondary: bool = True,
) -> Path:
    """Generate an Advanced SubStation Alpha (.ass) file with dual-line styling."""
    v = config.video
    s = config.subtitle

    center_x = v.width // 2
    center_y = (v.height // 2) + s.center_y_offset_px
    top_y = center_y - (s.line_gap_px // 2)
    bottom_y = center_y + (s.line_gap_px // 2)

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {v.width}\n"
        f"PlayResY: {v.height}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Secondary,{s.secondary_font},{s.secondary_font_size},"
        f"{s.secondary_primary_color},&H000000FF,{s.secondary_outline_color},"
        f"{s.secondary_back_color},{s.secondary_bold},0,0,0,100,100,0,0,1,"
        f"{s.secondary_outline},{s.secondary_shadow},5,"
        f"{s.horizontal_margin},{s.horizontal_margin},0,1\n"
        f"Style: Bengali,{s.bengali_font},{s.bengali_font_size},"
        f"{s.bengali_primary_color},&H000000FF,{s.bengali_outline_color},"
        f"{s.bengali_back_color},{s.bengali_bold},0,0,0,100,100,0,0,1,"
        f"{s.bengali_outline},{s.bengali_shadow},5,"
        f"{s.horizontal_margin},{s.horizontal_margin},0,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    events: list[str] = []
    fade_tag = rf"\fad({s.fade_in_ms},{s.fade_out_ms})"

    for seg in segments:
        start_ts = format_ass_time(float(seg["start"]))
        end_ts = format_ass_time(float(seg["end"]))
        bengali_text = _escape_ass_text(str(seg.get("bengali", "")))
        urdu_text = _escape_ass_text(str(seg.get("urdu", "")))

        if show_secondary and urdu_text:
            events.append(
                f"Dialogue: 0,{start_ts},{end_ts},Secondary,,0,0,0,,"
                rf"{{{fade_tag}\an5\pos({center_x},{top_y})}}{urdu_text}"
            )
            bn_y = bottom_y
        else:
            bn_y = center_y

        if bengali_text:
            events.append(
                f"Dialogue: 1,{start_ts},{end_ts},Bengali,,0,0,0,,"
                rf"{{{fade_tag}\an5\pos({center_x},{bn_y})}}{bengali_text}"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path
