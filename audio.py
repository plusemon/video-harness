"""Voiceover synthesis (Edge-TTS / ElevenLabs) and timestamp extraction."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any, Literal

import requests

from agent import VerseLine
from config import AppConfig

TTSEngine = Literal["edge-tts", "elevenlabs"]
AlignBackend = Literal["auto", "stable-ts", "whisper", "edge-boundaries", "proportional"]


def get_audio_duration(audio_path: Path) -> float:
    """Return audio duration in seconds using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return max(0.1, float(result.stdout.strip()))
    except (FileNotFoundError, subprocess.CalledProcessError, ValueError):
        return 0.0


async def _edge_tts_synthesize_async(
    text: str,
    output_path: Path,
    voice: str,
    rate: str,
) -> list[dict[str, Any]]:
    try:
        import edge_tts
    except ImportError as exc:
        raise ImportError(
            "edge-tts is not installed. Run: pip install edge-tts"
        ) from exc

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    boundaries: list[dict[str, Any]] = []
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            chunk_type = chunk.get("type")
            if chunk_type == "audio":
                audio_file.write(chunk["data"])
            elif chunk_type in ("SentenceBoundary", "WordBoundary"):
                offset_sec = chunk.get("offset", 0) / 10_000_000.0
                duration_sec = chunk.get("duration", 0) / 10_000_000.0
                boundaries.append(
                    {
                        "type": chunk_type,
                        "text": chunk.get("text", ""),
                        "start": offset_sec,
                        "end": offset_sec + duration_sec,
                    }
                )
    return boundaries


def _elevenlabs_synthesize(
    text: str,
    output_path: Path,
    config: AppConfig,
    voice_id: str | None = None,
) -> None:
    if not config.elevenlabs_api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set.")
    resolved_voice_id = voice_id or config.audio.elevenlabs_voice_id
    if not resolved_voice_id:
        raise RuntimeError("ELEVENLABS_VOICE_ID is not set.")

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{resolved_voice_id}"
    headers = {
        "xi-api-key": config.elevenlabs_api_key,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": text,
        "model_id": config.audio.elevenlabs_model_id,
        "voice_settings": {
            "stability": 0.45,
            "similarity_boost": 0.75,
            "style": 0.35,
            "use_speaker_boost": True,
        },
    }
    response = requests.post(url, headers=headers, json=payload, timeout=120)
    response.raise_for_status()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(response.content)


def synthesize_voiceover(
    lines: list[VerseLine],
    output_path: Path,
    config: AppConfig,
    engine: TTSEngine = "edge-tts",
    voice: str | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Synthesize Bengali voiceover and return (audio_path, optional_boundaries)."""
    full_text = "\n".join(line.bengali.strip() for line in lines if line.bengali.strip())

    if engine == "edge-tts":
        boundaries = asyncio.run(
            _edge_tts_synthesize_async(
                text=full_text,
                output_path=output_path,
                voice=voice or config.audio.edge_tts_voice,
                rate=config.audio.edge_tts_rate,
            )
        )
        return output_path, boundaries

    if engine == "elevenlabs":
        _elevenlabs_synthesize(
            text=full_text,
            output_path=output_path,
            config=config,
            voice_id=voice,
        )
        return output_path, []

    raise ValueError(f"Unsupported TTS engine: {engine}")


def _align_with_proportional(
    lines: list[VerseLine],
    total_duration: float,
) -> list[dict[str, Any]]:
    """Fallback alignment proportional to character length."""
    if total_duration <= 0:
        total_duration = max(3.0 * len(lines), 6.0)
    weights = [max(len(line.bengali.strip()), 1) for line in lines]
    total_weight = sum(weights)
    cursor = 0.0
    segments: list[dict[str, Any]] = []
    for idx, (line, weight) in enumerate(zip(lines, weights)):
        seg_dur = total_duration * (weight / total_weight)
        start = round(cursor, 3)
        end = round(cursor + seg_dur, 3)
        segments.append(
            {
                "index": idx,
                "bengali": line.bengali.strip(),
                "urdu": line.urdu.strip(),
                "start": start,
                "end": end,
            }
        )
        cursor += seg_dur
    return segments


def _align_with_edge_boundaries(
    lines: list[VerseLine],
    boundaries: list[dict[str, Any]],
    total_duration: float,
) -> list[dict[str, Any]] | None:
    sentence_bounds = [b for b in boundaries if b.get("type") == "SentenceBoundary"]
    if len(sentence_bounds) == len(lines):
        return [
            {
                "index": idx,
                "bengali": line.bengali.strip(),
                "urdu": line.urdu.strip(),
                "start": round(bound["start"], 3),
                "end": round(max(bound["end"], bound["start"] + 0.5), 3),
            }
            for idx, (line, bound) in enumerate(zip(lines, sentence_bounds))
        ]
    if total_duration > 0 and sentence_bounds:
        return _align_with_proportional(lines, total_duration)
    return None


def _align_with_stable_ts(
    audio_path: Path,
    lines: list[VerseLine],
    model_name: str,
) -> list[dict[str, Any]]:
    import stable_whisper  # type: ignore[import-not-found]

    model = stable_whisper.load_model(model_name)
    full_text = "\n".join(line.bengali.strip() for line in lines)
    result = model.align(str(audio_path), full_text, language="bn")
    raw_segments = result.segments
    if len(raw_segments) == len(lines):
        return [
            {
                "index": idx,
                "bengali": line.bengali.strip(),
                "urdu": line.urdu.strip(),
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
            }
            for idx, (line, seg) in enumerate(zip(lines, raw_segments))
        ]
    total_duration = float(raw_segments[-1].end) if raw_segments else 0.0
    return _align_with_proportional(lines, total_duration)


def _align_with_whisper(
    audio_path: Path,
    lines: list[VerseLine],
    model_name: str,
) -> list[dict[str, Any]]:
    import whisper  # type: ignore[import-not-found]

    model = whisper.load_model(model_name)
    result = model.transcribe(str(audio_path), language="bn", word_timestamps=True)
    raw_segments = result.get("segments", [])
    total_duration = float(raw_segments[-1]["end"]) if raw_segments else 0.0
    if len(raw_segments) == len(lines):
        return [
            {
                "index": idx,
                "bengali": line.bengali.strip(),
                "urdu": line.urdu.strip(),
                "start": round(float(seg["start"]), 3),
                "end": round(float(seg["end"]), 3),
            }
            for idx, (line, seg) in enumerate(zip(lines, raw_segments))
        ]
    return _align_with_proportional(lines, total_duration)


def extract_timestamps(
    audio_path: Path,
    lines: list[VerseLine],
    config: AppConfig,
    boundaries: list[dict[str, Any]] | None = None,
    backend: AlignBackend = "auto",
) -> list[dict[str, Any]]:
    """Extract normalized line-level timestamps for the given voiceover."""
    total_duration = get_audio_duration(audio_path)

    if backend in ("auto", "stable-ts"):
        try:
            return _align_with_stable_ts(audio_path, lines, config.audio.whisper_model)
        except ImportError:
            if backend == "stable-ts":
                raise

    if backend in ("auto", "whisper"):
        try:
            return _align_with_whisper(audio_path, lines, config.audio.whisper_model)
        except ImportError:
            if backend == "whisper":
                raise

    if backend in ("auto", "edge-boundaries") and boundaries:
        aligned = _align_with_edge_boundaries(lines, boundaries, total_duration)
        if aligned is not None:
            return aligned

    return _align_with_proportional(lines, total_duration)


def save_timestamps_json(segments: list[dict[str, Any]], output_path: Path) -> Path:
    """Persist timestamped subtitle segments as UTF-8 JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(segments, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output_path
