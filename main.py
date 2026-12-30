#!/usr/bin/env python3
"""CLI entry point for the AI Video Automation Harness."""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

from agent import ReelScript, VerseLine, generate_script
from audio import (
    extract_timestamps,
    get_audio_duration,
    save_timestamps_json,
    synthesize_voiceover,
)
from config import AppConfig, get_config
from effects import BACKGROUND_EFFECT_IDS, resolve_background_effect
from render import build_ffmpeg_command, render_video
from subtitle import build_ass_subtitles


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip().lower()
    slug = re.sub(r"[-\s]+", "_", cleaned)
    return slug[:48] or "poetry_reel"


def _pick_first_file(directory: Path, extensions: tuple[str, ...]) -> Path | None:
    if not directory.is_dir():
        return None
    for ext in extensions:
        matches = sorted(directory.glob(f"*{ext}"))
        if matches:
            return matches[0]
    return None


def _build_dry_run_script(topic: str, show_secondary: bool) -> ReelScript:
    sample_lines = [
        VerseLine(
            bengali="রাতের নিস্তব্ধতায় মন কথা বলে,",
            urdu="رات کی خاموشی میں دل بات کرتا ہے،",
            style="warm, slow storytelling",
        ),
        VerseLine(
            bengali="পুরনো স্মৃতিগুলো নীরবে জ্বলে।",
            urdu="پرانی یادیں چپ چاپ جلتی ہیں۔",
            style="tender, nostalgic",
        ),
        VerseLine(
            bengali="কেউ বোঝে না এই নীরব ব্যথা,",
            urdu="کوئی نہیں سمجھتا یہ خاموش درد،",
            style="quiet ache",
        ),
        VerseLine(
            bengali="চোখের কোণে জমে থাকে অব্যক্ত কথা।",
            urdu="آنکھوں کے کونے میں رکی ان کہی بات۔",
            style="tearful, intimate",
        ),
        VerseLine(
            bengali="সময় বদলায়, মানুষ দূরে যায়,",
            urdu="وقت بدلتا ہے، لوگ دور چلے جاتے ہیں،",
            style="resigned, reflective",
        ),
        VerseLine(
            bengali="তবু কিছু অনুভূতি চিরদিন থেকে যায়।",
            urdu="پھر بھی کچھ احساس ہمیشہ رہ جاتے ہیں۔",
            style="warm, hopeful ending",
        ),
    ]
    if not show_secondary:
        sample_lines = [
            VerseLine(bengali=line.bengali, urdu="", style=line.style)
            for line in sample_lines
        ]
    return ReelScript(
        topic=topic,
        title=topic,
        lines=sample_lines,
        bg_prompt="Moody rain-lit window at night, deep blue aesthetic, minimalist, 9:16 vertical, no text",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate 9:16 vertical bilingual poetry/quote Reels from a topic."
    )
    parser.add_argument("topic", help="Topic or prompt for the poetry Reel.")
    parser.add_argument("--bg-image", type=Path, help="Optional background image path.")
    parser.add_argument("--bg-audio", type=Path, help="Optional ambient BGM audio path.")
    parser.add_argument("--overlay", type=Path, help="Optional dust/particle overlay video path.")
    parser.add_argument(
        "--bg-effect",
        choices=BACKGROUND_EFFECT_IDS,
        default="auto",
        help="Background cinematic motion preset (default: auto, follows script mood).",
    )
    parser.add_argument(
        "--bg-intensity",
        type=float,
        default=1.0,
        help="Background motion intensity, 0.5 to 1.5 (default: 1.0).",
    )
    parser.add_argument("--brand", type=str, help="Watermark brand name text.")
    parser.add_argument(
        "--provider",
        choices=("auto", "gemini", "openai"),
        default="auto",
        help="LLM provider for script generation (default: auto).",
    )
    parser.add_argument("--model", type=str, help="Optional LLM model override.")
    parser.add_argument(
        "--base-url",
        type=str,
        help="Optional OpenAI-compatible API base URL override.",
    )
    parser.add_argument(
        "--api-key",
        type=str,
        help="Optional OpenAI-compatible API key override.",
    )
    parser.add_argument(
        "--tts",
        choices=("edge-tts", "elevenlabs", "gemini-tts"),
        default="edge-tts",
        help="TTS engine for Bengali voiceover (default: edge-tts).",
    )
    parser.add_argument(
        "--tts-model",
        type=str,
        help="Gemini TTS model override (gemini-3.8-flash-tts or gemini-3.8-flash-lite-tts).",
    )
    parser.add_argument("--voice", type=str, help="Optional TTS voice name/ID override.")
    parser.add_argument(
        "--align",
        choices=(
            "auto",
            "stable-ts",
            "whisper",
            "edge-boundaries",
            "silencedetect",
            "proportional",
        ),
        default="auto",
        help="Timestamp alignment backend (default: auto).",
    )
    parser.add_argument(
        "--secondary-lang",
        default="Urdu",
        help="Secondary subtitle language (default: Urdu; pass 'none' to disable).",
    )
    parser.add_argument("--output", type=Path, help="Output .mp4 file path.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate script JSON, .ass subtitles, and print FFmpeg command without rendering.",
    )
    return parser


def run_pipeline(args: argparse.Namespace, config: AppConfig | None = None) -> int:
    cfg = config or get_config()
    if args.base_url:
        cfg.openai_base_url = args.base_url
    if args.api_key:
        cfg.openai_api_key = args.api_key
    if getattr(args, "tts_model", None):
        cfg.audio.gemini_tts_model = args.tts_model
    cfg.ensure_dirs()

    show_secondary = args.secondary_lang.strip().lower() != "none"
    slug = _slugify(args.topic)
    output_mp4 = args.output or (cfg.output_dir / f"{slug}.mp4")

    script_json_path = cfg.temp_dir / f"{slug}_script.json"
    voiceover_path = cfg.temp_dir / f"{slug}_voice.mp3"
    timestamps_path = cfg.temp_dir / f"{slug}_timestamps.json"
    ass_path = cfg.temp_dir / f"{slug}.ass"

    bg_image = args.bg_image or _pick_first_file(cfg.assets_dir, (".jpg", ".jpeg", ".png", ".webp"))
    bg_audio = args.bg_audio or _pick_first_file(cfg.bgm_dir, (".mp3", ".wav", ".m4a", ".ogg"))
    overlay_video = args.overlay or _pick_first_file(cfg.overlays_dir, (".mp4", ".mov", ".webm"))
    brand_name = args.brand if args.brand is not None else cfg.watermark.text

    # 1. Script generation
    if args.dry_run:
        script = _build_dry_run_script(args.topic, show_secondary=show_secondary)
    else:
        script = generate_script(
            topic=args.topic,
            config=cfg,
            provider=args.provider,
            model=args.model,
            secondary_lang=args.secondary_lang,
        )

    cfg.video.bg_effect = resolve_background_effect(
        getattr(args, "bg_effect", "auto"), getattr(script, "mood", "")
    )
    cfg.video.bg_effect_intensity = min(
        1.5, max(0.5, float(getattr(args, "bg_intensity", 1.0)))
    )

    script_json_path.write_text(
        json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 2. Voiceover synthesis & timestamp extraction
    if args.dry_run:
        boundaries = []
        duration_sec = 3.0 * len(script.lines)
    else:
        _, boundaries = synthesize_voiceover(
            lines=script.lines,
            output_path=voiceover_path,
            config=cfg,
            engine=args.tts,
            voice=args.voice,
        )
        duration_sec = get_audio_duration(voiceover_path)

    segments = extract_timestamps(
        audio_path=voiceover_path,
        lines=script.lines,
        config=cfg,
        boundaries=boundaries,
        backend="proportional" if args.dry_run else args.align,
    )
    save_timestamps_json(segments, timestamps_path)
    if duration_sec <= 0 and segments:
        duration_sec = float(segments[-1]["end"])

    # 3. Styled .ass subtitle generation
    build_ass_subtitles(
        segments=segments,
        output_path=ass_path,
        config=cfg,
        show_secondary=show_secondary,
    )

    # 4. FFmpeg rendering (or print command in dry-run mode)
    if args.dry_run:
        cmd = build_ffmpeg_command(
            bg_image=bg_image,
            voiceover_audio=voiceover_path,
            subtitle_ass=ass_path,
            output_path=output_mp4,
            duration_sec=duration_sec,
            config=cfg,
            bg_audio=bg_audio,
            overlay_video=overlay_video,
            brand_name=brand_name,
        )
        print(f"Script JSON : {script_json_path}")
        print(f"Timestamps  : {timestamps_path}")
        print(f"Subtitles   : {ass_path}")
        print("FFmpeg cmd  :")
        print(shlex.join(cmd))
        return 0

    rendered = render_video(
        bg_image=bg_image,
        voiceover_audio=voiceover_path,
        subtitle_ass=ass_path,
        output_path=output_mp4,
        duration_sec=duration_sec,
        config=cfg,
        bg_audio=bg_audio,
        overlay_video=overlay_video,
        brand_name=brand_name,
    )
    print(f"Rendered Reel: {rendered}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run_pipeline(args)


if __name__ == "__main__":
    sys.exit(main())
