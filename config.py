"""Centralized configuration for the AI Video Automation Harness."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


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
    vignette_angle: str = "PI/4"
    overlay_opacity: float = 0.35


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


@dataclass
class AudioConfig:
    """TTS and audio mixing settings."""

    voice_volume: float = 1.0
    bgm_volume: float = 0.15
    bgm_fade_out_sec: float = 2.0
    edge_tts_voice: str = "bn-BD-NabanitaNeural"
    edge_tts_rate: str = "-10%"
    elevenlabs_voice_id: str = field(
        default_factory=lambda: os.getenv("ELEVENLABS_VOICE_ID", "")
    )
    elevenlabs_model_id: str = "eleven_multilingual_v2"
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
    font: str = "Noto Sans Bengali"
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
