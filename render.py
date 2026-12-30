"""FFmpeg subprocess orchestrator for compositing the 4-layer vertical Reel."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from config import AppConfig


def _escape_filter_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg filter arguments (e.g., ass=...)."""
    escaped = str(path.resolve()).replace("\\", "/")
    escaped = escaped.replace(":", r"\:")
    escaped = escaped.replace("'", r"\'")
    return escaped


def _escape_drawtext(text: str) -> str:
    """Escape text for FFmpeg drawtext filter."""
    return (
        text.replace("\\", r"\\")
        .replace(":", r"\:")
        .replace("'", r"\'")
        .replace("%", r"\%")
    )


def _watermark_position(config: AppConfig) -> tuple[str, str]:
    wm = config.watermark
    mx, my = wm.margin_x, wm.margin_y
    positions = {
        "top_left": (f"{mx}", f"{my}"),
        "top_right": (f"w-tw-{mx}", f"{my}"),
        "bottom_left": (f"{mx}", f"h-th-{my}"),
        "bottom_right": (f"w-tw-{mx}", f"h-th-{my}"),
    }
    return positions.get(wm.position, positions["bottom_right"])


def build_ffmpeg_command(
    bg_image: Path | None,
    voiceover_audio: Path,
    subtitle_ass: Path,
    output_path: Path,
    duration_sec: float,
    config: AppConfig,
    bg_audio: Path | None = None,
    overlay_video: Path | None = None,
    brand_name: str | None = None,
) -> list[str]:
    """Construct the full FFmpeg command list for rendering the final .mp4."""
    v = config.video
    a = config.audio
    wm = config.watermark
    duration = max(1.0, float(duration_sec))
    total_frames = max(1, int(round(duration * v.fps)))

    cmd: list[str] = ["ffmpeg", "-y"]
    input_idx = 0

    # Input 0: background image (or fallback moody solid canvas)
    if bg_image is not None:
        cmd.extend(["-loop", "1", "-t", f"{duration:.3f}", "-i", str(bg_image)])
    else:
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-t",
                f"{duration:.3f}",
                "-i",
                f"color=c=#0f172a:s={v.width}x{v.height}:r={v.fps}",
            ]
        )
    bg_idx = input_idx
    input_idx += 1

    # Optional looping dust/particle overlay
    overlay_idx: int | None = None
    if overlay_video is not None:
        cmd.extend(["-stream_loop", "-1", "-i", str(overlay_video)])
        overlay_idx = input_idx
        input_idx += 1

    # Voiceover audio
    cmd.extend(["-i", str(voiceover_audio)])
    voice_idx = input_idx
    input_idx += 1

    # Optional background music track
    bgm_idx: int | None = None
    if bg_audio is not None:
        cmd.extend(["-stream_loop", "-1", "-i", str(bg_audio)])
        bgm_idx = input_idx
        input_idx += 1

    # --- Build filter_complex ---
    filters: list[str] = []

    # Layer 1: Background scale/crop + optional Ken Burns + dark vignette
    bg_chain = (
        f"[{bg_idx}:v]scale={v.width}:{v.height}:force_original_aspect_ratio=increase,"
        f"crop={v.width}:{v.height}"
    )
    if v.enable_ken_burns:
        bg_chain += (
            f",zoompan=z='min(zoom+{v.ken_burns_zoom_speed},{v.ken_burns_max_zoom})':"
            f"d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"s={v.width}x{v.height}:fps={v.fps}"
        )
    else:
        bg_chain += f",fps={v.fps}"

    bg_chain += f",vignette=angle={v.vignette_angle},format=rgba[bg]"
    filters.append(bg_chain)

    video_label = "[bg]"

    # Optional transparent dust/particle overlay blended via screen mode
    if overlay_idx is not None:
        filters.append(
            f"[{overlay_idx}:v]scale={v.width}:{v.height}:force_original_aspect_ratio=increase,"
            f"crop={v.width}:{v.height},fps={v.fps},format=rgba[ov]"
        )
        filters.append(
            f"{video_label}[ov]blend=all_mode='screen':all_opacity={v.overlay_opacity}[bg_ov]"
        )
        video_label = "[bg_ov]"

    # Layer 3: Burned-in bilingual ASS subtitles
    escaped_ass = _escape_filter_path(subtitle_ass)
    ass_filter = f"ass='{escaped_ass}'"
    fonts_dir = config.assets_dir / "fonts"
    if fonts_dir.is_dir():
        ass_filter += f":fontsdir='{_escape_filter_path(fonts_dir)}'"
    filters.append(f"{video_label}{ass_filter}[subbed]")
    video_label = "[subbed]"

    # Layer 4: Subtle corner text watermark
    watermark_text = (brand_name if brand_name is not None else wm.text).strip()
    if watermark_text:
        wx, wy = _watermark_position(config)
        escaped_wm = _escape_drawtext(watermark_text)
        filters.append(
            f"{video_label}drawtext=text='{escaped_wm}':"
            f"font='{wm.font}':fontsize={wm.font_size}:"
            f"fontcolor=white@{wm.opacity:.2f}:x={wx}:y={wy}[vout]"
        )
        video_label = "[vout]"

    # Layer 2: Audio mix (voice 100%, BGM ducked under voice via sidechain
    # compression, mixed without amix normalization, then loudness-normalized)
    if bgm_idx is not None:
        fade_start = max(0.0, duration - a.bgm_fade_out_sec)
        filters.append(
            f"[{voice_idx}:a]volume={a.voice_volume:.2f},asplit=2[vo_mix][vo_sc]"
        )
        filters.append(
            f"[{bgm_idx}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,"
            f"volume={a.bgm_volume:.2f},"
            f"afade=t=out:st={fade_start:.3f}:d={a.bgm_fade_out_sec:.3f}[bgm]"
        )
        filters.append(
            "[bgm][vo_sc]sidechaincompress="
            f"threshold={a.duck_threshold:.3f}:ratio={a.duck_ratio:.1f}:"
            f"attack={a.duck_attack_ms}:release={a.duck_release_ms}[bgm_ducked]"
        )
        filters.append(
            "[vo_mix][bgm_ducked]amix=inputs=2:duration=first:"
            "dropout_transition=0:normalize=0[amix]"
        )
        filters.append(
            f"[amix]loudnorm=I={a.loudnorm_i:.1f}:TP={a.loudnorm_tp:.1f}:"
            f"LRA={a.loudnorm_lra:.1f},aresample=48000[aout]"
        )
        audio_label = "[aout]"
    else:
        filters.append(
            f"[{voice_idx}:a]volume={a.voice_volume:.2f},"
            f"loudnorm=I={a.loudnorm_i:.1f}:TP={a.loudnorm_tp:.1f}:"
            f"LRA={a.loudnorm_lra:.1f},aresample=48000[aout]"
        )
        audio_label = "[aout]"

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            video_label,
            "-map",
            audio_label,
            "-t",
            f"{duration:.3f}",
            "-c:v",
            v.video_codec,
            "-pix_fmt",
            v.pixel_format,
            "-crf",
            str(v.crf),
            "-preset",
            v.preset,
            "-c:a",
            v.audio_codec,
            "-b:a",
            v.audio_bitrate,
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return cmd


def render_video(
    bg_image: Path | None,
    voiceover_audio: Path,
    subtitle_ass: Path,
    output_path: Path,
    duration_sec: float,
    config: AppConfig,
    bg_audio: Path | None = None,
    overlay_video: Path | None = None,
    brand_name: str | None = None,
) -> Path:
    """Execute FFmpeg to render the final 9:16 vertical MP4 Reel."""
    if shutil.which("ffmpeg") is None:
        raise RuntimeError(
            "ffmpeg is not installed or not in PATH. "
            "Install it first (e.g. `sudo apt install -y ffmpeg`)."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_ffmpeg_command(
        bg_image=bg_image,
        voiceover_audio=voiceover_audio,
        subtitle_ass=subtitle_ass,
        output_path=output_path,
        duration_sec=duration_sec,
        config=config,
        bg_audio=bg_audio,
        overlay_video=overlay_video,
        brand_name=brand_name,
    )

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"FFmpeg failed with exit code {result.returncode}:\n{result.stderr}"
        )
    return output_path
