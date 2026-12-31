"""Centralized configuration for the AI Video Automation Harness."""

from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
_ASS_COLOR_RE = re.compile(r"^&H([0-9a-fA-F]{8})$")


def hex_to_ass_color(value: str, default: str = "#FFFFFF") -> str:
    """Convert ``#RRGGBB`` to ASS ``&HAABBGGRR`` (opaque alpha)."""
    text = (value or "").strip()
    if _ASS_COLOR_RE.match(text):
        return f"&H00{text[4:]}"
    match = _HEX_COLOR_RE.match(text) or _HEX_COLOR_RE.match(default)
    if not match:
        return "&H00FFFFFF"
    rgb = match.group(1).upper()
    return f"&H00{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}"


def ass_to_hex_color(value: str, default: str = "#FFFFFF") -> str:
    """Convert ASS ``&HAABBGGRR`` to ``#RRGGBB`` for the UI."""
    match = _ASS_COLOR_RE.match((value or "").strip())
    if not match:
        return default
    bgr = match.group(1)
    return f"#{bgr[6:8]}{bgr[4:6]}{bgr[2:4]}".upper()


# Bundled fonts live in assets/fonts and are passed to libass via fontsdir, so
# the studio only offers fonts that both the browser and FFmpeg can render.
FONT_CATALOG: dict[str, list[dict[str, str]]] = {
    "bengali": [
        {
            "name": "Noto Serif Bengali",
            "label": "Noto Serif Bengali",
            "regular": "NotoSerifBengali-Regular.ttf",
            "bold": "NotoSerifBengali-Bold.ttf",
        },
        {
            "name": "Noto Sans Bengali",
            "label": "Noto Sans Bengali",
            "regular": "NotoSansBengali-Regular.ttf",
            "bold": "NotoSansBengali-Bold.ttf",
        },
        {
            "name": "Hind Siliguri",
            "label": "Hind Siliguri (Modern)",
            "regular": "HindSiliguri-Regular.ttf",
            "bold": "HindSiliguri-Bold.ttf",
        },
        {
            "name": "Galada",
            "label": "Galada (Calligraphy)",
            "regular": "Galada-Regular.ttf",
            "bold": "Galada-Regular.ttf",
        },
        {
            "name": "Tiro Bangla",
            "label": "Tiro Bangla (Elegant Serif)",
            "regular": "TiroBangla-Regular.ttf",
            "bold": "TiroBangla-Regular.ttf",
        },
        {
            "name": "Atma",
            "label": "Atma (Playful Display)",
            "regular": "Atma-Regular.ttf",
            "bold": "Atma-Bold.ttf",
        },
        {
            "name": "Mina",
            "label": "Mina (Stylish)",
            "regular": "Mina-Regular.ttf",
            "bold": "Mina-Bold.ttf",
        },
    ],
    "urdu": [
        {
            "name": "Noto Nastaliq Urdu",
            "label": "Noto Nastaliq Urdu",
            "regular": "NotoNastaliqUrdu-Regular.ttf",
            "bold": "NotoNastaliqUrdu-Bold.ttf",
        },
        {
            "name": "Noto Naskh Arabic",
            "label": "Noto Naskh Arabic",
            "regular": "NotoNaskhArabic-Regular.ttf",
            "bold": "NotoNaskhArabic-Bold.ttf",
        },
        {
            "name": "Noto Kufi Arabic",
            "label": "Noto Kufi Arabic",
            "regular": "NotoKufiArabic-Regular.ttf",
            "bold": "NotoKufiArabic-Bold.ttf",
        },
        {
            "name": "Noto Sans Arabic",
            "label": "Noto Sans Arabic",
            "regular": "NotoSansArabic-Regular.ttf",
            "bold": "NotoSansArabic-Bold.ttf",
        },
    ],
}


@lru_cache(maxsize=32)
def _ttf_line_height_ratio(path_text: str) -> float:
    """Return the font's natural line height as a multiple of its em size.

    libass interprets ASS ``Fontsize`` as the font's full line height, while
    browsers interpret CSS ``font-size`` as the em size. Scaling the ASS size
    by this ratio makes the rendered video match the live CSS preview.
    """
    try:
        data = Path(path_text).read_bytes()
        num_tables = struct.unpack(">H", data[4:6])[0]
        tables: dict[str, int] = {}
        for i in range(num_tables):
            off = 12 + i * 16
            tag = data[off : off + 4].decode("latin1")
            offset = struct.unpack(">I", data[off + 8 : off + 12])[0]
            tables[tag] = offset
        units_per_em = struct.unpack(">H", data[tables["head"] + 18 : tables["head"] + 20])[0]
        ascender, descender = struct.unpack(
            ">hh", data[tables["hhea"] + 4 : tables["hhea"] + 8]
        )
        ratio = (ascender - descender) / float(units_per_em or 1000)
        return ratio if 0.5 <= ratio <= 4.0 else 1.4
    except Exception:  # noqa: BLE001
        return 1.4


def font_line_height(assets_dir: Path, font_name: str, default: float = 1.4) -> float:
    """Return the line-height ratio for a bundled font, or a safe default."""
    wanted = (font_name or "").strip().lower()
    for entries in FONT_CATALOG.values():
        for entry in entries:
            if entry["name"].lower() == wanted:
                font_path = assets_dir / "fonts" / entry["regular"]
                if font_path.is_file():
                    return _ttf_line_height_ratio(str(font_path))
    return default


@dataclass
class VideoConfig:
    """Video canvas and encoding settings."""

    width: int = 1080
    height: int = 1920
    fps: int = 30
    video_codec: str = "libx264"
    pixel_format: str = "yuv420p"
    crf: int = 20
    preset: str = "medium"
    audio_codec: str = "aac"
    audio_bitrate: str = "192k"
    enable_ken_burns: bool = True
    ken_burns_zoom_speed: float = 0.0008
    ken_burns_max_zoom: float = 1.12
    # Background motion preset ("auto" resolves from the script mood).
    bg_effect: str = "auto"
    bg_effect_intensity: float = 1.0
    vignette_angle: str = "PI/4"
    overlay_opacity: float = 0.35
    # Particle overlay source: "asset" (uploaded file), "generated" (procedural
    # clip from the params below), or "none".
    overlay_source: str = "asset"
    overlay_count: int = 110
    overlay_speed: float = 1.0
    overlay_direction: str = "up"
    overlay_size: float = 1.0
    overlay_twinkle: float = 1.0


@dataclass
class SubtitleConfig:
    """ASS subtitle styling (colors use &HAABBGGRR)."""

    bengali_font: str = "Noto Serif Bengali"
    bengali_font_size: int = 58
    bengali_primary_color: str = "&H00FFFFFF"  # Crisp white
    bengali_outline_color: str = "&H00000000"
    bengali_back_color: str = "&H80000000"
    bengali_outline: float = 2.5
    bengali_shadow: float = 2.0
    bengali_bold: int = -1  # True in ASS

    secondary_font: str = "Noto Nastaliq Urdu"
    secondary_font_size: int = 44
    secondary_primary_color: str = "&H00D8E8FF"  # Soft warm tint
    secondary_outline_color: str = "&H00000000"
    secondary_back_color: str = "&H80000000"
    secondary_outline: float = 2.0
    secondary_shadow: float = 1.5
    secondary_bold: int = 0

    fade_in_ms: int = 300
    fade_out_ms: int = 300
    line_gap_px: int = 86
    center_y_offset_px: int = 0
    horizontal_margin: int = 90

    # Per-caption controls. Positions are normalised (0..1) on the 1080x1920
    # canvas; font sizes are in reference canvas pixels (1080px wide).
    bengali_show: bool = True
    bengali_opacity: float = 1.0
    bengali_x: float = 0.5
    bengali_y: float = 0.5224
    bengali_fade_ms: int = 300

    # Caption animation presets (see shared/caption_animations.json).
    bengali_anim_preset: str = "fade"
    bengali_anim_intensity: float = 0.6
    bengali_anim_exit: bool = True

    secondary_show: bool = True
    secondary_opacity: float = 1.0
    secondary_x: float = 0.5
    secondary_y: float = 0.4776
    secondary_fade_ms: int = 300
    secondary_anim_preset: str = "fade"
    secondary_anim_intensity: float = 0.6
    secondary_anim_exit: bool = True


@dataclass
class AudioConfig:
    """TTS and audio mixing settings."""

    voice_volume: float = 1.0
    bgm_volume: float = 0.15
    bgm_fade_out_sec: float = 2.0
    # Sidechain ducking of BGM under the voice track.
    duck_threshold: float = 0.03
    duck_ratio: float = 8.0
    duck_attack_ms: int = 20
    duck_release_ms: int = 300
    # Final-mix loudness normalization (EBU R128).
    loudnorm_i: float = -14.0
    loudnorm_tp: float = -1.5
    loudnorm_lra: float = 11.0
    edge_tts_voice: str = "bn-BD-NabanitaNeural"
    edge_tts_rate: str = "-10%"
    elevenlabs_model_id: str = field(
        default_factory=lambda: os.getenv("ELEVENLABS_MODEL", "eleven_v3")
    )
    whisper_model: str = "base"
    gemini_tts_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
    )
    gemini_tts_voice: str = field(
        default_factory=lambda: os.getenv("GEMINI_TTS_VOICE", "Sulafat")
    )
    gemini_tts_daily_limit: int = field(
        default_factory=lambda: int(os.getenv("GEMINI_TTS_DAILY_LIMIT", "10") or 10)
    )


@dataclass
class WatermarkConfig:
    """Subtle corner watermark settings."""

    text: str = field(default_factory=lambda: os.getenv("BRAND_NAME", "@plusemon"))
    font: str = "DejaVu Sans"
    font_size: int = 32
    opacity: float = 0.45
    margin_x: int = 48
    margin_y: int = 64
    position: str = "bottom_right"  # top_left, top_right, bottom_left, bottom_right


@dataclass
class AppConfig:
    """Top-level configuration aggregating all sections."""

    base_dir: Path = BASE_DIR
    assets_dir: Path = field(default_factory=lambda: BASE_DIR / "assets")
    bgm_dir: Path = field(default_factory=lambda: BASE_DIR / "assets" / "bg_music")
    overlays_dir: Path = field(default_factory=lambda: BASE_DIR / "assets" / "overlays")
    output_dir: Path = field(default_factory=lambda: BASE_DIR / "output")
    temp_dir: Path = field(default_factory=lambda: BASE_DIR / "output" / ".tmp")

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", ""))
    elevenlabs_api_key: str = field(
        default_factory=lambda: os.getenv("ELEVENLABS_API_KEY", "")
    )
    gemini_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    )
    openai_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    )

    # Retry/timeout policy for LLM provider calls.
    llm_max_retries: int = field(
        default_factory=lambda: int(os.getenv("LLM_MAX_RETRIES", "3") or 3)
    )
    llm_retry_base_delay_sec: float = field(
        default_factory=lambda: float(os.getenv("LLM_RETRY_BASE_DELAY_SEC", "2") or 2)
    )
    llm_retry_max_delay_sec: float = field(
        default_factory=lambda: float(os.getenv("LLM_RETRY_MAX_DELAY_SEC", "30") or 30)
    )
    llm_retry_jitter: float = field(
        default_factory=lambda: float(os.getenv("LLM_RETRY_JITTER", "0") or 0)
    )
    llm_timeout_sec: float = field(
        default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SEC", "30") or 30)
    )
    gemini_timeout_ms: int = field(
        default_factory=lambda: int(os.getenv("GEMINI_TIMEOUT_MS", "30000") or 30000)
    )

    video: VideoConfig = field(default_factory=VideoConfig)
    subtitle: SubtitleConfig = field(default_factory=SubtitleConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    watermark: WatermarkConfig = field(default_factory=WatermarkConfig)

    def ensure_dirs(self) -> None:
        """Create required runtime directories if missing."""
        for directory in (
            self.assets_dir,
            self.bgm_dir,
            self.overlays_dir,
            self.output_dir,
            self.temp_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def get_config() -> AppConfig:
    """Return a freshly loaded AppConfig instance."""
    return AppConfig()
