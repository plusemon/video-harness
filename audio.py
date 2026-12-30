"""Voiceover synthesis (Edge-TTS / ElevenLabs) and timestamp extraction."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import requests

from agent import VerseLine
from config import AppConfig
from speech_tags import (
    canonicalize_speech_tags,
    extract_speech_tags,
    is_pause_tag,
    iter_tag_tokens,
    pause_seconds,
    strip_speech_tags,
)

log = logging.getLogger(__name__)

TTSEngine = Literal["edge-tts", "elevenlabs", "gemini-tts"]
AlignBackend = Literal[
    "auto", "stable-ts", "whisper", "edge-boundaries", "silencedetect", "proportional"
]

GEMINI_TTS_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")
PACIFIC = ZoneInfo("America/Los_Angeles")
_SILENCE_START_RE = re.compile(r"silence_start:\s*(-?[0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*(-?[0-9.]+)")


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


def _pacific_now() -> datetime:
    return datetime.now(PACIFIC)


def _quota_path(config: AppConfig) -> Path:
    return config.output_dir / ".quota.json"


def _read_quota(config: AppConfig) -> dict[str, Any]:
    """Return today's Pacific-date request ledger, resetting stale counts."""
    today = _pacific_now().date().isoformat()
    counts: dict[str, int] = {}
    try:
        data = json.loads(_quota_path(config).read_text(encoding="utf-8"))
        if (
            isinstance(data, dict)
            and data.get("date") == today
            and isinstance(data.get("counts"), dict)
        ):
            counts = {str(k): int(v) for k, v in data["counts"].items()}
    except (OSError, ValueError, TypeError):
        counts = {}
    return {"date": today, "counts": counts}


def _bump_quota(config: AppConfig, model: str) -> None:
    ledger = _read_quota(config)
    ledger["counts"][model] = ledger["counts"].get(model, 0) + 1
    path = _quota_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")


def quota_snapshot(
    config: AppConfig, models: tuple[str, ...] = GEMINI_TTS_MODELS
) -> dict[str, Any]:
    """Today's per-model Gemini TTS counts; the free tier resets at midnight Pacific."""
    ledger = _read_quota(config)
    limit = max(0, int(config.audio.gemini_tts_daily_limit))
    now = _pacific_now()
    reset = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=PACIFIC)
    return {
        "date": ledger["date"],
        "limit": limit,
        "reset_at": reset.isoformat(),
        "models": {
            model: {
                "used": ledger["counts"].get(model, 0),
                "remaining": max(0, limit - ledger["counts"].get(model, 0)),
            }
            for model in models
        },
    }


def _gemini_cache_path(
    config: AppConfig,
    model: str,
    voice: str,
    lines: list[VerseLine],
    suffix: str = ".mp3",
) -> Path:
    """Cache file keyed by model + voice + per-line text and style."""
    key_material = "\n".join(
        f"{canonicalize_speech_tags(line.bengali.strip())}|{(line.style or '').strip()}"
        for line in lines
    )
    digest = hashlib.sha256(
        f"{model}|{voice}|{key_material}".encode("utf-8")
    ).hexdigest()
    return config.output_dir / ".cache" / "tts" / f"{digest}{suffix}"


def _gemini_tts_synthesize(
    lines: list[VerseLine],
    output_path: Path,
    config: AppConfig,
    voice: str | None = None,
    model: str | None = None,
) -> None:
    """One Gemini TTS request for the whole script, one part per line with its own style."""
    try:
        from google import genai
    except ImportError as exc:
        raise ImportError(
            "google-genai is not installed. Run: pip install google-genai"
        ) from exc

    api_key = config.gemini_api_key or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")
    model = model or config.audio.gemini_tts_model or "gemini-3.8-flash-tts"
    resolved_voice = voice or config.audio.gemini_tts_voice or "Sulafat"

    cached = _gemini_cache_path(config, model, resolved_voice, lines, output_path.suffix)
    if cached.is_file():
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cached, output_path)
        log.info("Gemini TTS cache hit for %s (%s) — no request used", model, resolved_voice)
        return

    parts: list[dict[str, Any]] = []
    for line in lines:
        text = canonicalize_speech_tags(line.bengali.strip(), drop_unknown_angle=True)
        if not text or not strip_speech_tags(text):
            continue
        part: dict[str, Any] = {"text": text}
        style = (line.style or "").strip()
        if style:
            part["speech_metadata"] = {"style": style}
        parts.append(part)
    if not parts:
        raise RuntimeError("No script lines to synthesize.")

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    try:
        response = client.models.generate_content(
            model=model,
            contents=[{"role": "user", "parts": parts}],
            config={
                "response_modalities": ["AUDIO"],
                "speech_config": {"voice_config": {"voice": resolved_voice}},
            },
        )
    except Exception as exc:  # noqa: BLE001 - SDK raises APIError subclasses
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        message = str(exc)
        if code == 429 or "429" in message or "RESOURCE_EXHAUSTED" in message:
            used = _read_quota(config)["counts"].get(model, 0)
            raise RuntimeError(
                f"Gemini TTS quota exhausted for {model} (HTTP 429). "
                f"The free tier allows {config.audio.gemini_tts_daily_limit} requests/day "
                f"per model; today's count is {used}. Nothing was retried or switched. "
                f"Choose Draft (gemini-3.8-flash-lite-tts) or Final (gemini-3.8-flash-tts) "
                f"yourself, or wait for the midnight Pacific reset. Details: {message}"
            ) from exc
        raise RuntimeError(f"Gemini TTS failed for {model}: {message}") from exc

    _bump_quota(config, model)

    audio_parts = [
        part.inline_data.data
        for part in response.candidates[0].content.parts
        if part.inline_data is not None and part.inline_data.data
    ]
    if not audio_parts:
        raise RuntimeError(f"Gemini TTS returned no audio for {model}.")
    if len(audio_parts) > 1:
        log.warning("Gemini TTS returned %d audio parts; using the first", len(audio_parts))
    data = audio_parts[0]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wav_path = output_path.with_name(output_path.name + ".raw.wav")
    wav_path.write_bytes(data)
    if output_path.suffix.lower() == ".wav":
        wav_path.replace(output_path)
    else:
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(wav_path),
                "-codec:a",
                "libmp3lame",
                "-q:a",
                "2",
                str(output_path),
            ],
            capture_output=True,
            text=True,
        )
        wav_path.unlink(missing_ok=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"Could not convert Gemini TTS WAV to {output_path.suffix}: "
                f"{result.stderr[-400:]}"
            )

    cached.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(output_path, cached)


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


def elevenlabs_error_text(status_code: int, detail: str) -> str:
    """Format ElevenLabs API errors, calling out the free-plan Voice Library block."""
    message = (detail or "").strip()
    lowered = message.lower()
    is_library = status_code == 402 or any(
        marker in lowered
        for marker in (
            "voice library",
            "library voice",
            "free plan",
            "free tier",
            "paid plan",
            "subscription",
            "payment required",
        )
    )
    if is_library:
        return (
            "ElevenLabs Voice Library voices do not work via the API on the free plan. "
            "Use a voice you own, enter a custom voice ID, or upgrade your ElevenLabs plan. "
            f"(HTTP {status_code}: {message or 'payment required'})"
        )
    return f"ElevenLabs request failed (HTTP {status_code}): {message or 'unknown error'}"


def _elevenlabs_response_error(response: requests.Response) -> str:
    detail = ""
    try:
        data = response.json()
        value = data.get("detail") if isinstance(data, dict) else data
        if isinstance(value, dict):
            detail = str(value.get("message") or value)
        elif value:
            detail = str(value)
    except ValueError:
        pass
    if not detail:
        detail = (response.text or "").strip()[:500]
    return elevenlabs_error_text(response.status_code, detail)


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
    if response.status_code >= 400:
        raise RuntimeError(_elevenlabs_response_error(response))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(response.content)


def _script_audio_items(lines: list[VerseLine]) -> list[dict[str, Any]]:
    """Split script lines into speech chunks and real pauses for non-Gemini TTS."""
    items: list[dict[str, Any]] = []
    buffer: list[str] = []

    def flush() -> None:
        text = strip_speech_tags("".join(buffer)).strip()
        if text:
            items.append({"kind": "speech", "text": text})
        buffer.clear()

    for line in lines:
        text = line.bengali or ""
        cursor = 0
        for token in iter_tag_tokens(text):
            buffer.append(text[cursor : token.start])
            if token.canonical and is_pause_tag(token.canonical):
                flush()
                items.append(
                    {"kind": "pause", "seconds": max(0.05, pause_seconds(token.canonical))}
                )
            cursor = token.end
        buffer.append(text[cursor:])
        buffer.append("\n")
    flush()
    return items


def _concat_audio_parts(
    parts: list[tuple[str, Any]], output_path: Path
) -> None:
    """Concatenate audio files and generated silence with FFmpeg."""
    audio_parts = [value for kind, value in parts if kind == "audio"]
    if len(parts) == 1 and parts[0][0] == "audio":
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(audio_parts[0], output_path)
        return

    cmd: list[str] = ["ffmpeg", "-y"]
    filters: list[str] = []
    for idx, (kind, value) in enumerate(parts):
        if kind == "audio":
            cmd += ["-i", str(value)]
        else:
            cmd += [
                "-f",
                "lavfi",
                "-t",
                f"{float(value):.3f}",
                "-i",
                "anullsrc=r=24000:cl=mono",
            ]
        filters.append(
            f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=24000:"
            f"channel_layouts=mono[a{idx}]"
        )
    concat_inputs = "".join(f"[a{i}]" for i in range(len(parts)))
    filters.append(
        f"{concat_inputs}concat=n={len(parts)}:v=0:a=1[out]"
    )
    cmd += ["-filter_complex", ";".join(filters), "-map", "[out]"]
    suffix = output_path.suffix.lower()
    if suffix == ".wav":
        cmd += ["-codec:a", "pcm_s16le"]
    else:
        cmd += ["-codec:a", "libmp3lame", "-q:a", "2"]
    cmd.append(str(output_path))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"Could not assemble TTS audio with pauses: {result.stderr[-400:]}"
        )


def _synthesize_non_gemini(
    lines: list[VerseLine],
    output_path: Path,
    config: AppConfig,
    engine: str,
    voice: str | None,
    full_text: str,
) -> tuple[Path, list[dict[str, Any]]]:
    items = _script_audio_items(lines)
    expressive_tags = [
        tag
        for line in lines
        for tag in extract_speech_tags(line.bengali)
        if not is_pause_tag(tag)
    ]
    if expressive_tags:
        log.warning(
            "%s does not support inline vocal tags; stripped %d tag(s): %s",
            engine,
            len(expressive_tags),
            ", ".join(f"<{tag}>" for tag in expressive_tags),
        )
    if not items:
        raise RuntimeError("No script lines to synthesize.")
    has_pauses = any(item["kind"] == "pause" for item in items)

    if not has_pauses:
        speech = strip_speech_tags(full_text)
        if engine == "edge-tts":
            boundaries = asyncio.run(
                _edge_tts_synthesize_async(
                    text=speech,
                    output_path=output_path,
                    voice=voice or config.audio.edge_tts_voice,
                    rate=config.audio.edge_tts_rate,
                )
            )
            return output_path, boundaries
        _elevenlabs_synthesize(
            text=speech,
            output_path=output_path,
            config=config,
            voice_id=voice,
        )
        return output_path, []

    boundaries: list[dict[str, Any]] = []
    parts: list[tuple[str, Any]] = []
    offset = 0.0
    with tempfile.TemporaryDirectory(
        prefix=".tts-split-", dir=str(output_path.parent if output_path.parent.exists() else None)
    ) as tmp:
        tmp_dir = Path(tmp)
        chunk_index = 0
        for item in items:
            if item["kind"] == "pause":
                seconds = float(item["seconds"])
                parts.append(("silence", seconds))
                offset += seconds
                continue
            chunk_path = tmp_dir / f"chunk-{chunk_index}.mp3"
            chunk_index += 1
            if engine == "edge-tts":
                chunk_bounds = asyncio.run(
                    _edge_tts_synthesize_async(
                        text=item["text"],
                        output_path=chunk_path,
                        voice=voice or config.audio.edge_tts_voice,
                        rate=config.audio.edge_tts_rate,
                    )
                )
                for bound in chunk_bounds:
                    shifted = dict(bound)
                    shifted["start"] = float(shifted.get("start", 0.0)) + offset
                    shifted["end"] = float(shifted.get("end", 0.0)) + offset
                    boundaries.append(shifted)
            else:
                _elevenlabs_synthesize(
                    text=item["text"],
                    output_path=chunk_path,
                    config=config,
                    voice_id=voice,
                )
            parts.append(("audio", chunk_path))
            offset += get_audio_duration(chunk_path)
        _concat_audio_parts(parts, output_path)
    return output_path, boundaries


def synthesize_voiceover(
    lines: list[VerseLine],
    output_path: Path,
    config: AppConfig,
    engine: TTSEngine = "edge-tts",
    voice: str | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Synthesize voiceover and return (audio_path, optional_boundaries)."""
    if engine == "gemini-tts":
        _gemini_tts_synthesize(lines, output_path, config, voice=voice)
        return output_path, []

    full_text = "\n".join(
        strip_speech_tags(line.bengali) for line in lines if strip_speech_tags(line.bengali)
    )

    if engine in ("edge-tts", "elevenlabs"):
        return _synthesize_non_gemini(
            lines=lines,
            output_path=output_path,
            config=config,
            engine=engine,
            voice=voice,
            full_text=full_text,
        )

    raise ValueError(f"Unsupported TTS engine: {engine}")


def _make_segment(index: int, line: VerseLine, start: float, end: float) -> dict[str, Any]:
    """Build a subtitle segment with vocal tags stripped from the text."""
    return {
        "index": index,
        "bengali": strip_speech_tags(line.bengali),
        "urdu": line.urdu.strip(),
        "start": round(max(0.0, start), 3),
        "end": round(end if end > start else start + 0.5, 3),
    }


def _align_with_proportional(
    lines: list[VerseLine],
    total_duration: float,
) -> list[dict[str, Any]]:
    """Fallback alignment proportional to character length."""
    if total_duration <= 0:
        total_duration = max(3.0 * len(lines), 6.0)
    weights = [max(len(strip_speech_tags(line.bengali)), 1) for line in lines]
    total_weight = sum(weights)
    cursor = 0.0
    segments: list[dict[str, Any]] = []
    for idx, (line, weight) in enumerate(zip(lines, weights)):
        seg_dur = total_duration * (weight / total_weight)
        segments.append(_make_segment(idx, line, cursor, cursor + seg_dur))
        cursor += seg_dur
    return segments


def _align_with_edge_boundaries(
    lines: list[VerseLine],
    boundaries: list[dict[str, Any]],
    total_duration: float,
) -> list[dict[str, Any]] | None:
    sentence_bounds = [b for b in boundaries if b.get("type") == "SentenceBoundary"]
    if len(sentence_bounds) != len(lines):
        return None
    return [
        _make_segment(idx, line, bound["start"], max(bound["end"], bound["start"] + 0.5))
        for idx, (line, bound) in enumerate(zip(lines, sentence_bounds))
    ]


def _detect_silences(
    audio_path: Path, noise_db: int = -35, min_silence: float = 0.25
) -> list[tuple[float, float]]:
    """Return (start, end) silence spans found by ffmpeg silencedetect."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(audio_path),
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_silence}",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        return []
    silences: list[tuple[float, float]] = []
    start: float | None = None
    for line in result.stderr.splitlines():
        match = _SILENCE_START_RE.search(line)
        if match:
            start = max(0.0, float(match.group(1)))
            continue
        match = _SILENCE_END_RE.search(line)
        if match and start is not None:
            silences.append((start, float(match.group(1))))
            start = None
    return silences


def _split_by_silences(
    silences: list[tuple[float, float]],
    total_duration: float,
    line_count: int,
) -> list[tuple[float, float]] | None:
    """Split a clip into line_count speech spans using detected silences."""
    if line_count <= 0 or total_duration <= 0:
        return None
    clipped = sorted(
        (min(max(0.0, s), total_duration), min(max(0.0, e), total_duration))
        for s, e in silences
        if e > s
    )
    # Speech spans are the complement of silences.
    spans: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in clipped:
        if start - cursor > 0.05:
            spans.append((cursor, start))
        cursor = max(cursor, end)
    if total_duration - cursor > 0.05:
        spans.append((cursor, total_duration))
    if len(spans) == line_count:
        return spans
    if line_count == 1:
        return [(0.0, total_duration)]
    if len(spans) < line_count or len(clipped) < line_count - 1:
        return None
    # More pauses than lines: keep the longest (line_count - 1) pauses as dividers.
    dividers = sorted(clipped, key=lambda s: s[1] - s[0], reverse=True)[
        : line_count - 1
    ]
    edges = [0.0]
    for start, end in sorted(dividers):
        edges.extend([start, end])
    edges.append(total_duration)
    return [(edges[i], edges[i + 1]) for i in range(0, len(edges), 2)]


def _align_with_silence(
    lines: list[VerseLine],
    silences: list[tuple[float, float]],
    total_duration: float,
) -> list[dict[str, Any]] | None:
    spans = _split_by_silences(silences, total_duration, len(lines))
    if spans is None:
        return None
    return [
        _make_segment(idx, line, start, end)
        for idx, (line, (start, end)) in enumerate(zip(lines, spans))
    ]


def _spans_from_words(
    lines: list[VerseLine],
    words: list[tuple[str, float, float]],
) -> list[tuple[float, float]] | None:
    """Group aligned words into per-line spans when the word sequence matches."""
    counts = [len(strip_speech_tags(line.bengali).split()) for line in lines]
    if not counts or any(count == 0 for count in counts):
        return None
    if len(words) != sum(counts):
        return None
    spans: list[tuple[float, float]] = []
    cursor = 0
    for count in counts:
        group = words[cursor : cursor + count]
        cursor += count
        spans.append(
            (
                min(word[1] for word in group),
                max(word[2] for word in group),
            )
        )
    return spans


def _align_with_stable_ts(
    audio_path: Path,
    lines: list[VerseLine],
    model_name: str,
) -> list[dict[str, Any]] | None:
    import stable_whisper  # type: ignore[import-not-found]

    model = stable_whisper.load_model(model_name)
    full_text = "\n".join(strip_speech_tags(line.bengali) for line in lines)
    result = model.align(str(audio_path), full_text, language="bn")
    raw_segments = getattr(result, "segments", None) or []
    if len(raw_segments) == len(lines):
        return [
            _make_segment(idx, line, float(seg.start), float(seg.end))
            for idx, (line, seg) in enumerate(zip(lines, raw_segments))
        ]
    words: list[tuple[str, float, float]] = []
    for seg in raw_segments:
        for word in getattr(seg, "words", None) or []:
            token = str(getattr(word, "word", "")).strip()
            if token:
                words.append((token, float(word.start), float(word.end)))
    spans = _spans_from_words(lines, words)
    if spans is None:
        return None
    return [
        _make_segment(idx, line, start, end)
        for idx, (line, (start, end)) in enumerate(zip(lines, spans))
    ]


def _align_with_whisper(
    audio_path: Path,
    lines: list[VerseLine],
    model_name: str,
) -> list[dict[str, Any]] | None:
    import whisper  # type: ignore[import-not-found]

    model = whisper.load_model(model_name)
    result = model.transcribe(str(audio_path), language="bn", word_timestamps=True)
    raw_segments = result.get("segments", [])
    if len(raw_segments) == len(lines):
        return [
            _make_segment(idx, line, float(seg["start"]), float(seg["end"]))
            for idx, (line, seg) in enumerate(zip(lines, raw_segments))
        ]
    words: list[tuple[str, float, float]] = []
    for seg in raw_segments:
        for word in seg.get("words") or []:
            token = str(word.get("word", "")).strip()
            if token:
                words.append(
                    (token, float(word.get("start", 0.0)), float(word.get("end", 0.0)))
                )
    spans = _spans_from_words(lines, words)
    if spans is None:
        return None
    return [
        _make_segment(idx, line, start, end)
        for idx, (line, (start, end)) in enumerate(zip(lines, spans))
    ]


def _normalize_segments(
    segments: list[dict[str, Any]], total_duration: float
) -> list[dict[str, Any]]:
    """Clamp segments to the audio and guarantee ordered, non-overlapping spans."""
    limit = round(total_duration, 3) if total_duration > 0 else None
    normalized: list[dict[str, Any]] = []
    cursor = 0.0
    for idx, seg in enumerate(segments):
        start = max(cursor, 0.0, float(seg["start"]))
        end = max(float(seg["end"]), start + 0.3)
        if limit is not None:
            if start > limit - 0.001:
                start = max(cursor, limit - 0.001)
            end = min(end, limit)
        start = round(start, 3)
        end = round(max(end, start + 0.001), 3)
        item = dict(seg)
        item["index"] = idx
        item["start"] = start
        item["end"] = end
        cursor = end
        normalized.append(item)
    return normalized


def extract_timestamps(
    audio_path: Path,
    lines: list[VerseLine],
    config: AppConfig,
    boundaries: list[dict[str, Any]] | None = None,
    backend: AlignBackend = "auto",
    warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Extract normalized, non-overlapping line-level timestamps for a voiceover."""
    total_duration = get_audio_duration(audio_path)
    aligned: list[dict[str, Any]] | None = None

    if backend in ("auto", "edge-boundaries") and boundaries:
        aligned = _align_with_edge_boundaries(lines, boundaries, total_duration)

    if aligned is None and backend in ("auto", "silencedetect"):
        aligned = _align_with_silence(
            lines, _detect_silences(audio_path), total_duration
        )

    if aligned is None and backend in ("auto", "stable-ts"):
        try:
            aligned = _align_with_stable_ts(
                audio_path, lines, config.audio.whisper_model
            )
        except ImportError:
            if backend == "stable-ts":
                raise
        except Exception as exc:  # noqa: BLE001 - auto mode keeps trying other backends
            if backend == "stable-ts":
                raise
            log.warning("stable-ts alignment failed, continuing with fallbacks: %s", exc)

    if aligned is None and backend in ("auto", "whisper"):
        try:
            aligned = _align_with_whisper(audio_path, lines, config.audio.whisper_model)
        except ImportError:
            if backend == "whisper":
                raise
        except Exception as exc:  # noqa: BLE001
            if backend == "whisper":
                raise
            log.warning("whisper alignment failed, continuing with fallbacks: %s", exc)

    if aligned is None:
        aligned = _align_with_proportional(lines, total_duration)
        if backend != "proportional":
            message = (
                f"Timing fell back to proportional alignment for {len(lines)} lines "
                f"because backend '{backend}' produced no line-splitting data."
            )
            log.warning(message)
            if warnings is not None:
                warnings.append(message)

    return _normalize_segments(aligned, total_duration)


def save_timestamps_json(segments: list[dict[str, Any]], output_path: Path) -> Path:
    """Persist timestamped subtitle segments as UTF-8 JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(segments, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output_path
