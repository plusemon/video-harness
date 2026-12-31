"""FastAPI backend for the Video Harness web studio.

Wraps the existing pipeline modules (agent, audio, subtitle, render) with a
small REST API and stores every run as a self-contained folder under
``output/<run_id>/``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import requests

from agent import (
    ALLOWED_SPEECH_TAGS,
    MAX_STYLE_CHARS,
    MAX_STYLE_WORDS,
    MAX_TAGS_PER_LINE,
    MAX_TAGS_PER_SCRIPT,
    ReelScript,
    VerseLine,
    _clean_direction,
    _direction_issue,
    _tag_boundary_issues,
    generate_concept,
    generate_script,
    generate_script_checked,
)
from speech_tags import (
    canonicalize_speech_tags,
    has_speech_tags,
    iter_tag_tokens,
    public_registry,
)
from audio import (
    GEMINI_TTS_MODELS,
    _edge_tts_synthesize_async,
    _gemini_tts_synthesize,
    elevenlabs_error_text,
    extract_timestamps,
    get_audio_duration,
    quota_snapshot,
    save_timestamps_json,
    strip_speech_tags,
    synthesize_voiceover,
)
from config import (
    FONT_CATALOG,
    AppConfig,
    ass_to_hex_color,
    font_line_height,
    get_config,
    hex_to_ass_color,
)
from caption_animations import (
    caption_animation_catalog_public,
    clamp_caption_animation_intensity,
    resolve_caption_animation,
)
from effects import (
    BACKGROUND_EFFECT_IDS,
    effect_catalog_public,
    effect_label,
    mood_rules_public,
    resolve_background_effect,
)
from render import render_video
from overlays import get_generated_overlay
from subtitle import build_ass_subtitles

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

BACKGROUND_EXTS = (".jpg", ".jpeg", ".png", ".webp")
MUSIC_EXTS = (".mp3",)
OVERLAY_EXTS = (".mp4", ".webm", ".mov")

WATERMARK_POSITIONS = {"top_left", "top_right", "bottom_left", "bottom_right"}
TTS_ENGINES = {"edge-tts", "elevenlabs", "gemini-tts"}
LLM_PROVIDERS = {"auto", "gemini", "openai"}

ELEVENLABS_MODELS = [
    {"id": "eleven_v3", "label": "Eleven v3 — Bengali supported", "bengali": True},
    {
        "id": "eleven_multilingual_v2",
        "label": "Eleven Multilingual v2 — no Bengali",
        "bengali": False,
    },
    {
        "id": "eleven_flash_v2_5",
        "label": "Eleven Flash v2.5 — no Bengali",
        "bengali": False,
    },
]
# From `edge-tts --list-voices`, all bn-BD and bn-IN voices.
EDGE_VOICES = [
    {"id": "bn-BD-NabanitaNeural", "label": "Nabanita — bn-BD (Female)"},
    {"id": "bn-BD-PradeepNeural", "label": "Pradeep — bn-BD (Male)"},
    {"id": "bn-IN-BashkarNeural", "label": "Bashkar — bn-IN (Male)"},
    {"id": "bn-IN-TanishaaNeural", "label": "Tanishaa — bn-IN (Female)"},
]
GEMINI_PREVIEW_MODEL = "gemini-3.8-flash-lite-tts"
VOICE_PREVIEW_TEXT = "আসসালামু আলাইকুম, এটি একটি ছোট ভয়েস প্রিভিউ।"



app = FastAPI(title="Video Harness Studio", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------


class Settings(BaseModel):
    """All tunable settings coming from the studio UI."""

    provider: Literal["auto", "gemini", "openai"] = "auto"
    tts_engine: Literal["edge-tts", "elevenlabs", "gemini-tts"] = "edge-tts"
    tts_model: str = "gemini-3.8-flash-tts"
    elevenlabs_model: str = "eleven_v3"
    voice: str = ""
    voice_volume: float = Field(default=1.0, ge=0.0, le=3.0)
    bgm_volume: float = Field(default=0.15, ge=0.0, le=2.0)
    bgm_fade_out_sec: float = Field(default=2.0, ge=0.0, le=30.0)
    # Background cinematic motion preset ("auto" resolves from the script mood).
    bg_effect: Literal[
        "auto",
        "off",
        "classic_ken_burns",
        "slow_push",
        "pull_back",
        "pan_left",
        "pan_right",
        "diagonal_drift",
        "breathing_zoom",
    ] = "auto"
    bg_effect_intensity: float = Field(default=1.0, ge=0.5, le=1.5)
    # Particle overlay controls.
    overlay_source: Literal["none", "asset", "generated"] = "asset"
    overlay_count: int = Field(default=110, ge=1, le=300)
    overlay_speed: float = Field(default=1.0, ge=0.25, le=3.0)
    overlay_direction: Literal[
        "up", "down", "left", "right", "diagonal_up", "diagonal_down"
    ] = "up"
    overlay_size: float = Field(default=1.0, ge=0.5, le=2.5)
    overlay_twinkle: float = Field(default=1.0, ge=0.0, le=3.0)
    overlay_opacity: float = Field(default=0.35, ge=0.0, le=1.0)
    watermark_text: str = "@plusemon"
    watermark_position: Literal["top_left", "top_right", "bottom_left", "bottom_right"] = (
        "bottom_right"
    )
    # Legacy flat settings kept so old run.json files still load.
    bengali_font: str = "Noto Serif Bengali"
    secondary_font: str = "Noto Nastaliq Urdu"
    subtitle_fade_ms: int = Field(default=300, ge=0, le=2000)
    subtitle_fade_out_ms: int | None = None

    # Bangla caption controls
    bengali_show: bool = True
    bengali_size: float = Field(default=58, ge=8, le=300)
    bengali_color: str = "#FFFFFF"
    bengali_outline_color: str = "#000000"
    bengali_outline_width: float = Field(default=2.5, ge=0, le=30)
    bengali_shadow: float = Field(default=2.0, ge=0, le=30)
    bengali_opacity: float = Field(default=1.0, ge=0, le=1)
    bengali_x: float = Field(default=0.5, ge=0, le=1)
    bengali_y: float = Field(default=0.5224, ge=0, le=1)
    bengali_fade_ms: int = Field(default=300, ge=0, le=2000)
    bengali_anim_preset: str = "fade"
    bengali_anim_intensity: float = Field(default=0.6, ge=0, le=1)
    bengali_anim_exit: bool = True

    # Urdu caption controls
    urdu_show: bool = True
    urdu_font: str = "Noto Nastaliq Urdu"
    urdu_size: float = Field(default=44, ge=8, le=300)
    urdu_color: str = "#FFE8D8"
    urdu_outline_color: str = "#000000"
    urdu_outline_width: float = Field(default=2.0, ge=0, le=30)
    urdu_shadow: float = Field(default=1.5, ge=0, le=30)
    urdu_opacity: float = Field(default=1.0, ge=0, le=1)
    urdu_x: float = Field(default=0.5, ge=0, le=1)
    urdu_y: float = Field(default=0.4776, ge=0, le=1)
    urdu_fade_ms: int = Field(default=300, ge=0, le=2000)
    urdu_anim_preset: str = "fade"
    urdu_anim_intensity: float = Field(default=0.6, ge=0, le=1)
    urdu_anim_exit: bool = True


class LineInput(BaseModel):
    bengali: str = ""
    urdu: str = ""
    style: str = ""
    start: float | None = None
    end: float | None = None


class ScriptGenerateRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    provider: Literal["auto", "gemini", "openai"] = "auto"
    secondary_lang: str = "Urdu"
    tone: str = Field(default="", max_length=100)
    line_count: int | None = Field(default=None, ge=4, le=10)
    audience: str = Field(default="", max_length=200)
    run_id: str | None = None


class ConceptGenerateRequest(BaseModel):
    provider: Literal["auto", "gemini", "openai"] = "auto"
    tone: str = Field(default="", max_length=100)
    audience: str = Field(default="", max_length=200)
    avoid: str = Field(default="", max_length=500)


class VoicePreviewRequest(BaseModel):
    voice: str = Field(min_length=1, max_length=200)


class AudioGenerateRequest(BaseModel):
    run_id: str | None = None
    topic: str = ""
    title: str = ""
    mood: str = ""
    lines: list[LineInput] = Field(min_length=1)
    settings: Settings = Field(default_factory=Settings)
    align: Literal[
        "auto", "stable-ts", "whisper", "edge-boundaries", "silencedetect", "proportional"
    ] = "auto"


class RenderRequest(BaseModel):
    run_id: str
    topic: str = ""
    title: str = ""
    mood: str = ""
    lines: list[LineInput] = Field(default_factory=list)
    segments: list[dict[str, Any]] = Field(default_factory=list)
    settings: Settings = Field(default_factory=Settings)
    assets: dict[str, str | None] = Field(default_factory=dict)
    show_secondary: bool = True


class RunStateUpdateRequest(BaseModel):
    """Partial project-state update sent by the studio autosave."""

    topic: str | None = None
    title: str | None = None
    mood: str | None = None
    lines: list[LineInput] | None = None
    settings: Settings | None = None
    assets: dict[str, str | None] | None = None
    script_options: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text or "").strip("_").lower()
    return cleaned[:28] or "reel"


def _new_run_id(topic: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{stamp}_{_slugify(topic)}_{uuid.uuid4().hex[:4]}"


def _validate_run_id(run_id: str) -> str:
    if not RUN_ID_RE.match(run_id or ""):
        raise HTTPException(status_code=400, detail="Invalid run_id.")
    return run_id


def _run_dir(cfg: AppConfig, run_id: str) -> Path:
    _validate_run_id(run_id)
    path = (cfg.output_dir / run_id).resolve()
    if not path.is_relative_to(cfg.output_dir.resolve()):
        raise HTTPException(status_code=400, detail="Invalid run path.")
    return path


def _ensure_run_dir(cfg: AppConfig, run_id: str) -> Path:
    path = _run_dir(cfg, run_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_asset_name(filename: str, allowed_exts: tuple[str, ...], kind: str) -> str:
    name = Path(filename or "").name
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name).strip("._")
    if not name:
        raise HTTPException(status_code=400, detail="Invalid file name.")
    if not name.lower().endswith(allowed_exts):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported {kind} file type. Allowed: {', '.join(allowed_exts)}",
        )
    return name


def _asset_kind_dir(cfg: AppConfig, kind: str) -> Path:
    if kind == "background":
        return cfg.assets_dir / "backgrounds"
    if kind == "music":
        return cfg.bgm_dir
    if kind == "overlay":
        return cfg.overlays_dir
    raise HTTPException(status_code=400, detail="Unknown asset kind.")


def _resolve_asset(cfg: AppConfig, kind: str, name: str | None) -> Path | None:
    """Resolve an asset filename safely inside its asset directory."""
    if not name or name.lower() in {"none", "null"}:
        return None
    safe = Path(name).name
    if safe != name or safe in {".", ".."}:
        raise HTTPException(status_code=400, detail=f"Invalid asset name: {name}")
    directory = _asset_kind_dir(cfg, kind) if kind else None
    if directory is None:
        return None
    path = (directory / safe).resolve()
    if not path.is_relative_to(directory.resolve()) or not path.is_file():
        raise HTTPException(status_code=404, detail=f"Asset not found: {name}")
    return path


def _asset_url(kind: str, name: str) -> str:
    folder = {"background": "backgrounds", "music": "bg_music", "overlay": "overlays"}[kind]
    return f"/assets/{folder}/{name}"


def _list_assets(cfg: AppConfig) -> dict[str, list[dict[str, Any]]]:
    specs = {
        "background": (cfg.assets_dir / "backgrounds", BACKGROUND_EXTS),
        "music": (cfg.bgm_dir, MUSIC_EXTS),
        "overlay": (cfg.overlays_dir, OVERLAY_EXTS),
    }
    result: dict[str, list[dict[str, Any]]] = {}
    for kind, (directory, exts) in specs.items():
        items: list[dict[str, Any]] = []
        if directory.is_dir():
            for path in sorted(directory.iterdir()):
                if path.is_file() and path.suffix.lower() in exts and path.name != ".gitkeep":
                    stat = path.stat()
                    items.append(
                        {
                            "kind": kind,
                            "name": path.name,
                            "url": _asset_url(kind, path.name),
                            "size": stat.st_size,
                            "mtime": int(stat.st_mtime),
                        }
                    )
        result[kind] = items
    return result


def _apply_settings(cfg: AppConfig, s: Settings) -> None:
    """Mutate an AppConfig with values coming from the GUI."""
    sub = cfg.subtitle
    fields = s.model_fields_set
    cfg.audio.voice_volume = float(s.voice_volume)
    cfg.audio.bgm_volume = float(s.bgm_volume)
    cfg.audio.bgm_fade_out_sec = float(s.bgm_fade_out_sec)
    if "bg_effect" in fields:
        cfg.video.bg_effect = (
            s.bg_effect if s.bg_effect in BACKGROUND_EFFECT_IDS else "auto"
        )
        cfg.video.bg_effect_intensity = min(
            1.5, max(0.5, float(s.bg_effect_intensity))
        )
    else:
        # Legacy payloads predate background presets; map the old Ken Burns
        # toggle so reopening old runs keeps their original look.
        cfg.video.bg_effect = "classic_ken_burns" if cfg.video.enable_ken_burns else "off"
        cfg.video.bg_effect_intensity = 1.0
    cfg.video.overlay_opacity = float(s.overlay_opacity)
    cfg.video.overlay_source = s.overlay_source if "overlay_source" in fields else "asset"
    cfg.video.overlay_count = int(s.overlay_count)
    cfg.video.overlay_speed = float(s.overlay_speed)
    cfg.video.overlay_direction = s.overlay_direction
    cfg.video.overlay_size = float(s.overlay_size)
    cfg.video.overlay_twinkle = float(s.overlay_twinkle)
    if s.watermark_position in WATERMARK_POSITIONS:
        cfg.watermark.position = s.watermark_position
    cfg.watermark.text = (s.watermark_text or "").strip()
    if s.tts_model.strip():
        cfg.audio.gemini_tts_model = s.tts_model.strip()
    if s.elevenlabs_model.strip():
        cfg.audio.elevenlabs_model_id = s.elevenlabs_model.strip()
    if s.bengali_font.strip():
        sub.bengali_font = s.bengali_font.strip()
    if "urdu_font" in fields and s.urdu_font.strip():
        sub.secondary_font = s.urdu_font.strip()
    elif s.secondary_font.strip():
        sub.secondary_font = s.secondary_font.strip()

    legacy_fade = int(s.subtitle_fade_ms)
    cfg.subtitle.fade_in_ms = legacy_fade
    cfg.subtitle.fade_out_ms = int(
        s.subtitle_fade_out_ms if s.subtitle_fade_out_ms is not None else legacy_fade
    )
    bn_fade = int(s.bengali_fade_ms) if "bengali_fade_ms" in fields else legacy_fade
    ur_fade = int(s.urdu_fade_ms) if "urdu_fade_ms" in fields else legacy_fade

    sub.bengali_show = bool(s.bengali_show)
    sub.bengali_font_size = int(round(s.bengali_size))
    sub.bengali_primary_color = hex_to_ass_color(s.bengali_color, "#FFFFFF")
    sub.bengali_outline_color = hex_to_ass_color(s.bengali_outline_color, "#000000")
    sub.bengali_outline = float(s.bengali_outline_width)
    sub.bengali_shadow = float(s.bengali_shadow)
    sub.bengali_opacity = float(s.bengali_opacity)
    sub.bengali_x = float(s.bengali_x)
    sub.bengali_y = float(s.bengali_y)
    sub.bengali_fade_ms = max(0, min(2000, bn_fade))
    sub.bengali_anim_preset = resolve_caption_animation(s.bengali_anim_preset)
    sub.bengali_anim_intensity = clamp_caption_animation_intensity(
        s.bengali_anim_intensity
    )
    sub.bengali_anim_exit = bool(s.bengali_anim_exit)

    sub.secondary_show = bool(s.urdu_show)
    sub.secondary_font_size = int(round(s.urdu_size))
    sub.secondary_primary_color = hex_to_ass_color(s.urdu_color, "#FFE8D8")
    sub.secondary_outline_color = hex_to_ass_color(s.urdu_outline_color, "#000000")
    sub.secondary_outline = float(s.urdu_outline_width)
    sub.secondary_shadow = float(s.urdu_shadow)
    sub.secondary_opacity = float(s.urdu_opacity)
    sub.secondary_x = float(s.urdu_x)
    sub.secondary_y = float(s.urdu_y)
    sub.secondary_fade_ms = max(0, min(2000, ur_fade))
    sub.secondary_anim_preset = resolve_caption_animation(s.urdu_anim_preset)
    sub.secondary_anim_intensity = clamp_caption_animation_intensity(
        s.urdu_anim_intensity
    )
    sub.secondary_anim_exit = bool(s.urdu_anim_exit)


def _verse_lines(lines: list[LineInput]) -> list[VerseLine]:
    verses: list[VerseLine] = []
    total_tags = 0
    allowed_hint = ", ".join(f"<{tag}>" for tag in ALLOWED_SPEECH_TAGS)
    for i, line in enumerate(lines):
        bengali = line.bengali.strip()
        if not bengali:
            raise HTTPException(
                status_code=400, detail=f"Line {i + 1}: Bengali text is required."
            )
        tokens = iter_tag_tokens(bengali)
        bad_tokens = [token for token in tokens if not token.canonical]
        if bad_tokens:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Line {i + 1}: unsupported speech tag "
                    f"<{bad_tokens[0].normalized}>; allowed tags are {allowed_hint}."
                ),
            )
        if len(tokens) > MAX_TAGS_PER_LINE:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Line {i + 1}: uses {len(tokens)} speech tags; at most "
                    f"{MAX_TAGS_PER_LINE} per line is allowed."
                ),
            )
        boundary_issues = _tag_boundary_issues(bengali)
        if boundary_issues:
            raise HTTPException(
                status_code=400,
                detail=f"Line {i + 1}: {boundary_issues[0]}.",
            )
        if has_speech_tags(line.urdu):
            raise HTTPException(
                status_code=400,
                detail=f"Line {i + 1}: Urdu translation must not contain speech tags.",
            )
        bengali = canonicalize_speech_tags(bengali)
        total_tags += len(tokens)
        style = _clean_direction(line.style or "")
        if style:
            style_issue = _direction_issue(
                f"Line {i + 1}: delivery style",
                line.style,
                MAX_STYLE_CHARS,
                MAX_STYLE_WORDS,
            )
            if style_issue:
                raise HTTPException(
                    status_code=400,
                    detail=style_issue + ("" if style_issue.endswith(".") else "."),
                )
        verses.append(
            VerseLine(
                bengali=bengali,
                urdu=line.urdu.strip(),
                style=style,
            )
        )
    if not verses:
        raise HTTPException(status_code=400, detail="At least one script line is required.")
    if total_tags > MAX_TAGS_PER_SCRIPT:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Script uses {total_tags} speech tags; at most "
                f"{MAX_TAGS_PER_SCRIPT} in the whole script is allowed."
            ),
        )
    return verses


def _lines_payload(lines: list[LineInput]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for i, line in enumerate(lines):
        item: dict[str, Any] = {
            "bengali": line.bengali.strip(),
            "urdu": line.urdu.strip(),
            "style": (line.style or "").strip(),
        }
        if line.start is not None:
            item["start"] = float(line.start)
        if line.end is not None:
            item["end"] = float(line.end)
        payload.append(item)
    return payload


def _segments_from_lines(
    segments_in: list[dict[str, Any]], lines: list[LineInput]
) -> list[dict[str, Any]]:
    """Normalize incoming segments (preferred) or line start/end pairs."""
    segments: list[dict[str, Any]] = []
    if segments_in:
        source = segments_in
        for i, seg in enumerate(source):
            bengali = str(seg.get("bengali", "")).strip()
            urdu = str(seg.get("urdu", "")).strip()
            if not bengali and i < len(lines):
                bengali = lines[i].bengali.strip()
                urdu = urdu or lines[i].urdu.strip()
            bengali = strip_speech_tags(bengali)
            start = float(seg.get("start", 0.0))
            end = float(seg.get("end", start + 1.0))
            if end <= start:
                end = start + 0.5
            if bengali:
                segments.append(
                    {
                        "index": len(segments),
                        "bengali": bengali,
                        "urdu": urdu,
                        "start": round(max(0.0, start), 3),
                        "end": round(end, 3),
                    }
                )
    else:
        for line in lines:
            bengali = strip_speech_tags(line.bengali)
            if not bengali:
                continue
            start = float(line.start or 0.0)
            end = float(line.end if line.end is not None else start + 2.0)
            if end <= start:
                end = start + 0.5
            segments.append(
                {
                    "index": len(segments),
                    "bengali": bengali,
                    "urdu": line.urdu.strip(),
                    "start": round(max(0.0, start), 3),
                    "end": round(end, 3),
                }
            )
    if not segments:
        raise HTTPException(status_code=400, detail="No valid subtitle segments.")
    return segments


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _load_run_meta(run_dir: Path) -> dict[str, Any]:
    meta = _read_json(run_dir / "run.json")
    if not isinstance(meta, dict):
        return {}
    return meta


def _save_run_meta(run_dir: Path, meta: dict[str, Any]) -> None:
    meta["updated_at"] = _now_iso()
    _write_json(run_dir / "run.json", meta)


def _default_settings(cfg: AppConfig) -> Settings:
    """Build the UI defaults from the active AppConfig."""
    sub = cfg.subtitle
    return Settings(
        voice_volume=cfg.audio.voice_volume,
        bgm_volume=cfg.audio.bgm_volume,
        bgm_fade_out_sec=cfg.audio.bgm_fade_out_sec,
        bg_effect=cfg.video.bg_effect,
        bg_effect_intensity=cfg.video.bg_effect_intensity,
        overlay_source=(
            cfg.video.overlay_source
            if cfg.video.overlay_source in {"none", "asset", "generated"}
            else "asset"
        ),
        overlay_count=cfg.video.overlay_count,
        overlay_speed=cfg.video.overlay_speed,
        overlay_direction=cfg.video.overlay_direction,
        overlay_size=cfg.video.overlay_size,
        overlay_twinkle=cfg.video.overlay_twinkle,
        overlay_opacity=cfg.video.overlay_opacity,
        watermark_text=cfg.watermark.text,
        watermark_position=(
            cfg.watermark.position
            if cfg.watermark.position in WATERMARK_POSITIONS
            else "bottom_right"
        ),
        tts_model=cfg.audio.gemini_tts_model,
        elevenlabs_model=cfg.audio.elevenlabs_model_id,
        bengali_font=sub.bengali_font,
        secondary_font=sub.secondary_font,
        subtitle_fade_ms=sub.fade_in_ms,
        bengali_show=sub.bengali_show,
        bengali_size=sub.bengali_font_size,
        bengali_color=ass_to_hex_color(sub.bengali_primary_color, "#FFFFFF"),
        bengali_outline_color=ass_to_hex_color(sub.bengali_outline_color, "#000000"),
        bengali_outline_width=sub.bengali_outline,
        bengali_shadow=sub.bengali_shadow,
        bengali_opacity=sub.bengali_opacity,
        bengali_x=sub.bengali_x,
        bengali_y=sub.bengali_y,
        bengali_fade_ms=sub.bengali_fade_ms,
        bengali_anim_preset=sub.bengali_anim_preset,
        bengali_anim_intensity=sub.bengali_anim_intensity,
        bengali_anim_exit=sub.bengali_anim_exit,
        urdu_font=sub.secondary_font,
        urdu_show=sub.secondary_show,
        urdu_size=sub.secondary_font_size,
        urdu_color=ass_to_hex_color(sub.secondary_primary_color, "#FFE8D8"),
        urdu_outline_color=ass_to_hex_color(sub.secondary_outline_color, "#000000"),
        urdu_outline_width=sub.secondary_outline,
        urdu_shadow=sub.secondary_shadow,
        urdu_opacity=sub.secondary_opacity,
        urdu_x=sub.secondary_x,
        urdu_y=sub.secondary_y,
        urdu_fade_ms=sub.secondary_fade_ms,
        urdu_anim_preset=sub.secondary_anim_preset,
        urdu_anim_intensity=sub.secondary_anim_intensity,
        urdu_anim_exit=sub.secondary_anim_exit,
    )


def _available_fonts(cfg: AppConfig) -> dict[str, list[dict[str, Any]]]:
    """Only list fonts whose bundled files exist for libass/browser use."""
    fonts_dir = cfg.assets_dir / "fonts"
    result: dict[str, list[dict[str, Any]]] = {}
    for lang, entries in FONT_CATALOG.items():
        items: list[dict[str, Any]] = []
        for entry in entries:
            regular = fonts_dir / entry["regular"]
            if not regular.is_file():
                continue
            bold = fonts_dir / entry["bold"]
            items.append(
                {
                    "name": entry["name"],
                    "label": entry.get("label", entry["name"]),
                    "regular_url": f"/assets/fonts/{entry['regular']}",
                    "bold_url": (
                        f"/assets/fonts/{entry['bold']}" if bold.is_file() else None
                    ),
                    "line_height": round(
                        font_line_height(cfg.assets_dir, entry["name"]), 4
                    ),
                }
            )
        result[lang] = items
    return result


def _run_public(run_id: str, meta: dict[str, Any], run_dir: Path) -> dict[str, Any]:
    """Build the API representation of a run."""
    audio_path = run_dir / "voiceover.mp3"
    video_path = run_dir / "final.mp4"
    assets = meta.get("assets") or {}
    result = dict(meta)
    result["run_id"] = run_id
    result["has_audio"] = audio_path.is_file()
    result["has_video"] = video_path.is_file()
    result["audio_url"] = (
        f"/api/runs/{run_id}/audio?v={int(audio_path.stat().st_mtime)}"
        if audio_path.is_file()
        else None
    )
    result["video_url"] = (
        f"/api/runs/{run_id}/video?v={int(video_path.stat().st_mtime)}"
        if video_path.is_file()
        else None
    )
    for kind in ("background", "music", "overlay"):
        name = assets.get(kind) if isinstance(assets, dict) else None
        result[f"{kind}_url"] = _asset_url(kind, name) if name else None
    return result


# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------


@app.get("/v1/models")
def openai_compatible_models() -> dict[str, Any]:
    """Answer OpenAI-compatible model probes instead of returning a 404."""
    cfg = get_config()
    model_ids = [
        cfg.openai_model,
        cfg.gemini_model,
        *GEMINI_TTS_MODELS,
    ]
    seen: set[str] = set()
    data = []
    for model_id in model_ids:
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        data.append(
            {
                "id": model_id,
                "object": "model",
                "created": 0,
                "owned_by": "video-harness",
            }
        )
    return {"object": "list", "data": data}


@app.get("/api/health")
@app.get("/health")
def health() -> dict[str, Any]:
    cfg = get_config()
    defaults = _default_settings(cfg)
    return {
        "status": "ok",
        "has_gemini_key": bool(cfg.gemini_api_key),
        "has_openai_key": bool(cfg.openai_api_key),
        "has_elevenlabs_key": bool(cfg.elevenlabs_api_key),
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "gemini_tts_models": list(GEMINI_TTS_MODELS),
        "gemini_tts_voice": cfg.audio.gemini_tts_voice,
        "quota": quota_snapshot(cfg),
        "defaults": defaults.model_dump(),
        "background_effects": effect_catalog_public(),
        "background_effect_moods": mood_rules_public(),
        "caption_animations": caption_animation_catalog_public(),
    }


@app.get("/api/speech-tags")
def api_speech_tags() -> dict[str, Any]:
    payload = public_registry()
    payload["limits"] = {
        "max_tags_per_line": MAX_TAGS_PER_LINE,
        "max_tags_per_script": MAX_TAGS_PER_SCRIPT,
        "max_style_chars": MAX_STYLE_CHARS,
        "max_style_words": MAX_STYLE_WORDS,
    }
    return payload


@app.get("/api/fonts")
def api_fonts() -> dict[str, list[dict[str, Any]]]:
    cfg = get_config()
    return _available_fonts(cfg)


def _preview_cache_path(cfg: AppConfig, engine: str, voice: str, model: str = "") -> Path:
    key = f"{engine}|{model}|{voice}|{VOICE_PREVIEW_TEXT}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    return cfg.output_dir / ".cache" / "tts-previews" / f"{engine}-{digest}.mp3"


@app.get("/api/voices")
def api_voice_catalog() -> dict[str, Any]:
    return {"elevenlabs_models": ELEVENLABS_MODELS, "edge_voices": EDGE_VOICES}


@app.get("/api/voices/elevenlabs")
def api_elevenlabs_voices() -> dict[str, Any]:
    cfg = get_config()
    if not cfg.elevenlabs_api_key:
        raise HTTPException(status_code=400, detail="ELEVENLABS_API_KEY is not set.")
    voices: list[dict[str, Any]] = []
    token: str | None = None
    for _ in range(10):
        params: dict[str, Any] = {"page_size": 100}
        if token:
            params["next_page_token"] = token
        try:
            response = requests.get(
                "https://api.elevenlabs.io/v2/voices",
                headers={"xi-api-key": cfg.elevenlabs_api_key},
                params=params,
                timeout=30,
            )
        except requests.RequestException as exc:
            raise HTTPException(
                status_code=502, detail=f"Could not load ElevenLabs voices: {exc}"
            ) from exc
        if response.status_code >= 400:
            detail = ""
            try:
                data = response.json()
                raw = data.get("detail") if isinstance(data, dict) else data
                detail = (
                    str(raw.get("message") or raw) if isinstance(raw, dict) else str(raw or "")
                )
            except ValueError:
                detail = (response.text or "").strip()[:500]
            raise HTTPException(
                status_code=response.status_code
                if 400 <= response.status_code < 500
                else 502,
                detail=elevenlabs_error_text(response.status_code, detail),
            )
        data = response.json()
        for voice in data.get("voices") or []:
            if not isinstance(voice, dict) or not voice.get("voice_id"):
                continue
            voices.append(
                {
                    "voice_id": str(voice["voice_id"]),
                    "name": str(voice.get("name") or voice["voice_id"]),
                    "category": voice.get("category") or "",
                    "description": voice.get("description") or "",
                    "preview_url": voice.get("preview_url") or "",
                    "labels": voice.get("labels") or {},
                    "is_owner": bool(voice.get("is_owner")),
                }
            )
        if not data.get("has_more") or not data.get("next_page_token"):
            break
        token = str(data["next_page_token"])
    return {"voices": voices}


@app.post("/api/voices/gemini/preview")
def api_gemini_voice_preview(payload: VoicePreviewRequest) -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    voice = payload.voice.strip()
    if not voice:
        raise HTTPException(status_code=400, detail="Voice is required.")
    path = _preview_cache_path(cfg, "gemini", voice, GEMINI_PREVIEW_MODEL)
    cached = path.is_file()
    if not cached:
        try:
            _gemini_tts_synthesize(
                [VerseLine(bengali=VOICE_PREVIEW_TEXT)],
                path,
                cfg,
                voice=voice,
                model=GEMINI_PREVIEW_MODEL,
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=502, detail=f"Gemini voice preview failed: {exc}"
            ) from exc
    return {
        "voice": voice,
        "cached": cached,
        "audio_url": (
            f"/api/voices/gemini/preview/{voice}?v={int(path.stat().st_mtime)}"
        ),
        "quota": quota_snapshot(cfg),
    }


@app.get("/api/voices/gemini/preview/{voice}")
def api_get_gemini_voice_preview(voice: str) -> FileResponse:
    cfg = get_config()
    path = _preview_cache_path(cfg, "gemini", voice.strip(), GEMINI_PREVIEW_MODEL)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No cached preview for this voice.")
    return FileResponse(path, media_type="audio/mpeg", content_disposition_type="inline")


@app.post("/api/voices/edge/preview")
def api_edge_voice_preview(payload: VoicePreviewRequest) -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    voice = payload.voice.strip()
    if voice not in {item["id"] for item in EDGE_VOICES}:
        raise HTTPException(status_code=400, detail="Unknown Edge TTS voice.")
    path = _preview_cache_path(cfg, "edge", voice)
    cached = path.is_file()
    if not cached:
        try:
            asyncio.run(
                _edge_tts_synthesize_async(
                    VOICE_PREVIEW_TEXT, path, voice, cfg.audio.edge_tts_rate
                )
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=502, detail=f"Edge TTS voice preview failed: {exc}"
            ) from exc
    return {
        "voice": voice,
        "cached": cached,
        "audio_url": f"/api/voices/edge/preview/{voice}?v={int(path.stat().st_mtime)}",
    }


@app.get("/api/voices/edge/preview/{voice}")
def api_get_edge_voice_preview(voice: str) -> FileResponse:
    cfg = get_config()
    path = _preview_cache_path(cfg, "edge", voice.strip())
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No cached preview for this voice.")
    return FileResponse(path, media_type="audio/mpeg", content_disposition_type="inline")


@app.post("/api/concept/generate")
def api_generate_concept(payload: ConceptGenerateRequest) -> dict[str, Any]:
    cfg = get_config()
    try:
        topic = generate_concept(
            config=cfg,
            provider=payload.provider,
            tone=payload.tone,
            audience=payload.audience,
            avoid=payload.avoid,
        )
    except Exception as exc:  # noqa: BLE001 - surface provider errors to the UI
        raise HTTPException(status_code=502, detail=f"Concept generation failed: {exc}") from exc
    return {"topic": topic}


@app.post("/api/script/generate")
def api_generate_script(payload: ScriptGenerateRequest) -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    topic = payload.topic.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="Topic is required.")
    try:
        script, warnings = generate_script_checked(
            topic=topic,
            config=cfg,
            provider=payload.provider,
            secondary_lang=payload.secondary_lang or "Urdu",
            tone=payload.tone,
            line_count=payload.line_count,
            audience=payload.audience,
        )
    except Exception as exc:  # noqa: BLE001 - surface provider errors to the UI
        raise HTTPException(status_code=502, detail=f"Script generation failed: {exc}") from exc

    script_data = script.model_dump()
    if payload.run_id:
        run_id = _validate_run_id(payload.run_id)
        run_dir = _ensure_run_dir(cfg, run_id)
        meta = _load_run_meta(run_dir)
        meta.update({"topic": topic, "title": script.title})
    else:
        run_id = _new_run_id(topic)
        run_dir = _ensure_run_dir(cfg, run_id)
        meta = {
            "run_id": run_id,
            "topic": topic,
            "title": script.title,
            "created_at": _now_iso(),
        }

    meta["lines"] = script_data["lines"]
    meta["segments"] = []
    meta["script"] = script_data
    meta["script_options"] = {
        "tone": payload.tone.strip(),
        "line_count": payload.line_count,
        "audience": payload.audience.strip(),
    }
    meta["has_script"] = True
    meta.pop("rendered_at", None)
    _write_json(run_dir / "script.json", script_data)
    _save_run_meta(run_dir, meta)
    return {
        "run_id": run_id,
        "script": script_data,
        "warnings": warnings,
        "run": _run_public(run_id, meta, run_dir),
    }


@app.get("/api/assets")
def api_list_assets() -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    (cfg.assets_dir / "backgrounds").mkdir(parents=True, exist_ok=True)
    return _list_assets(cfg)


@app.post("/api/assets/upload")
def api_upload_asset(
    kind: Literal["background", "music", "overlay"] = Form(...),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    allowed = {
        "background": BACKGROUND_EXTS,
        "music": MUSIC_EXTS,
        "overlay": OVERLAY_EXTS,
    }[kind]
    name = _safe_asset_name(file.filename or "", allowed, kind)
    directory = _asset_kind_dir(cfg, kind)
    directory.mkdir(parents=True, exist_ok=True)

    target = directory / name
    stem, suffix = target.stem, target.suffix
    counter = 2
    while target.exists():
        target = directory / f"{stem}_{counter}{suffix}"
        counter += 1

    with target.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    file.file.close()
    stat = target.stat()
    return {
        "kind": kind,
        "name": target.name,
        "url": _asset_url(kind, target.name),
        "size": stat.st_size,
        "mtime": int(stat.st_mtime),
    }


@app.post("/api/audio/generate")
def api_generate_audio(payload: AudioGenerateRequest) -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    _apply_settings(cfg, payload.settings)
    verses = _verse_lines(payload.lines)

    if payload.run_id:
        run_id = _validate_run_id(payload.run_id)
        run_dir = _ensure_run_dir(cfg, run_id)
        meta = _load_run_meta(run_dir)
    else:
        run_id = _new_run_id(payload.topic or verses[0].bengali)
        run_dir = _ensure_run_dir(cfg, run_id)
        meta = {
            "run_id": run_id,
            "topic": payload.topic.strip() or "Untitled",
            "title": payload.title.strip() or "Untitled",
            "created_at": _now_iso(),
        }

    voiceover_path = run_dir / "voiceover.mp3"
    try:
        _, boundaries = synthesize_voiceover(
            lines=verses,
            output_path=voiceover_path,
            config=cfg,
            engine=payload.settings.tts_engine,
            voice=(payload.settings.voice or "").strip() or None,
        )
        duration = get_audio_duration(voiceover_path)
        timing_warnings: list[str] = []
        segments = extract_timestamps(
            audio_path=voiceover_path,
            lines=verses,
            config=cfg,
            boundaries=boundaries,
            backend=payload.align,
            warnings=timing_warnings,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Audio generation failed: {exc}") from exc

    if duration <= 0 and segments:
        duration = float(segments[-1]["end"])
    save_timestamps_json(segments, run_dir / "timestamps.json")

    lines_data = [
        {
            "bengali": verse.bengali,
            "urdu": verse.urdu,
            "style": verse.style,
            "start": seg.get("start", 0.0),
            "end": seg.get("end", 0.0),
        }
        for verse, seg in zip(verses, segments)
    ]

    meta.update(
        {
            "topic": payload.topic.strip() or meta.get("topic") or "",
            "title": payload.title.strip() or meta.get("title") or "",
            "lines": lines_data,
            "segments": segments,
            "settings": payload.settings.model_dump(),
            "audio_duration": round(duration, 3),
            "audio_generated_at": _now_iso(),
            "align": payload.align,
        }
    )
    # A new voiceover invalidates the previous render.
    meta.pop("rendered_at", None)
    old_video = run_dir / "final.mp4"
    if old_video.exists():
        old_video.unlink()

    mood = payload.mood.strip() or (meta.get("script") or {}).get("mood", "")
    _write_json(
        run_dir / "script.json",
        {
            "topic": meta.get("topic", ""),
            "title": meta.get("title", ""),
            "mood": mood,
            "lines": [{"bengali": v.bengali, "urdu": v.urdu, "style": v.style} for v in verses],
            "bg_prompt": (meta.get("script") or {}).get("bg_prompt", ""),
        },
    )
    _save_run_meta(run_dir, meta)

    public = _run_public(run_id, meta, run_dir)
    return {
        "run_id": run_id,
        "segments": segments,
        "lines": lines_data,
        "duration": round(duration, 3),
        "audio_url": public["audio_url"],
        "quota": quota_snapshot(cfg),
        "warnings": timing_warnings,
        "run": public,
    }


@app.post("/api/render")
def api_render(payload: RenderRequest) -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    run_id = _validate_run_id(payload.run_id)
    run_dir = _ensure_run_dir(cfg, run_id)
    meta = _load_run_meta(run_dir)

    voiceover_path = run_dir / "voiceover.mp3"
    if not voiceover_path.is_file():
        raise HTTPException(
            status_code=400,
            detail="No voiceover found for this run. Generate audio & timestamps first.",
        )

    _apply_settings(cfg, payload.settings)
    requested_effect = cfg.video.bg_effect
    mood = payload.mood.strip() or str((meta.get("script") or {}).get("mood") or "")
    resolved_effect = resolve_background_effect(requested_effect, mood)
    effect_intensity = cfg.video.bg_effect_intensity
    # The renderer consumes the concrete preset; run.json keeps both values so
    # the Studio can restore "Auto" without losing what it resolved to.
    cfg.video.bg_effect = resolved_effect
    lines = payload.lines or []
    if lines:
        _verse_lines(lines)

    segments_source = payload.segments
    if not segments_source:
        saved_segments = _read_json(run_dir / "timestamps.json")
        if isinstance(saved_segments, list):
            segments_source = saved_segments
    segments = _segments_from_lines(segments_source, lines)

    assets = payload.assets or {}
    bg_image = _resolve_asset(cfg, "background", assets.get("background"))
    bg_audio = _resolve_asset(cfg, "music", assets.get("music"))
    if cfg.video.overlay_source == "generated":
        overlay_video, _ = get_generated_overlay(
            cfg.temp_dir / "generated_overlays",
            count=cfg.video.overlay_count,
            speed=cfg.video.overlay_speed,
            direction=cfg.video.overlay_direction,
            size=cfg.video.overlay_size,
            twinkle=cfg.video.overlay_twinkle,
        )
    elif cfg.video.overlay_source == "none":
        overlay_video = None
    else:
        overlay_video = _resolve_asset(cfg, "overlay", assets.get("overlay"))

    show_secondary = payload.show_secondary and any(seg.get("urdu") for seg in segments)
    ass_path = run_dir / "subtitles.ass"
    build_ass_subtitles(
        segments=segments,
        output_path=ass_path,
        config=cfg,
        show_secondary=show_secondary,
    )

    duration = get_audio_duration(voiceover_path)
    if duration <= 0:
        duration = max(float(seg.get("end", 0.0)) for seg in segments)
    duration = max(duration, 1.0)

    output_path = run_dir / "final.mp4"
    try:
        render_video(
            bg_image=bg_image,
            voiceover_audio=voiceover_path,
            subtitle_ass=ass_path,
            output_path=output_path,
            duration_sec=duration,
            config=cfg,
            bg_audio=bg_audio,
            overlay_video=overlay_video,
            brand_name=cfg.watermark.text,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Render failed: {exc}") from exc

    save_timestamps_json(segments, run_dir / "timestamps.json")
    meta.update(
        {
            "topic": payload.topic.strip() or meta.get("topic") or "",
            "title": payload.title.strip() or meta.get("title") or "",
            "lines": _lines_payload(lines)
            if lines
            else [
                {
                    "bengali": seg.get("bengali", ""),
                    "urdu": seg.get("urdu", ""),
                    "start": seg.get("start", 0.0),
                    "end": seg.get("end", 0.0),
                }
                for seg in segments
            ],
            "segments": segments,
            "settings": payload.settings.model_dump(),
            "background_effect": {
                "requested": requested_effect,
                "resolved": resolved_effect,
                "intensity": round(effect_intensity, 3),
                "mood": mood,
                "label": effect_label(resolved_effect),
            },
            "assets": {
                "background": Path(bg_image).name if bg_image else None,
                "music": Path(bg_audio).name if bg_audio else None,
                "overlay": Path(overlay_video).name if overlay_video else None,
            },
            "show_secondary": show_secondary,
            "render_duration": round(duration, 3),
            "rendered_at": _now_iso(),
        }
    )
    _save_run_meta(run_dir, meta)
    public = _run_public(run_id, meta, run_dir)
    return {
        "run_id": run_id,
        "video_url": public["video_url"],
        "duration": round(duration, 3),
        "background_effect": meta["background_effect"],
        "run": public,
    }


@app.get("/api/runs")
def api_list_runs() -> dict[str, Any]:
    cfg = get_config()
    cfg.ensure_dirs()
    runs: list[dict[str, Any]] = []
    for directory in cfg.output_dir.iterdir():
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        meta = _read_json(directory / "run.json")
        if not isinstance(meta, dict):
            continue
        public = _run_public(directory.name, meta, directory)
        runs.append(
            {
                "run_id": directory.name,
                "topic": public.get("topic", ""),
                "title": public.get("title", ""),
                "created_at": public.get("created_at"),
                "updated_at": public.get("updated_at"),
                "has_script": bool(public.get("lines")),
                "has_audio": public["has_audio"],
                "has_video": public["has_video"],
                "rendered_at": public.get("rendered_at"),
                "video_url": public["video_url"],
            }
        )
    runs.sort(key=lambda r: r.get("updated_at") or r.get("created_at") or "", reverse=True)
    return {"runs": runs}


@app.get("/api/runs/{run_id}")
def api_get_run(run_id: str) -> dict[str, Any]:
    cfg = get_config()
    run_dir = _run_dir(cfg, run_id)
    if not run_dir.is_dir():
        raise HTTPException(status_code=404, detail="Run not found.")
    meta = _read_json(run_dir / "run.json")
    if not isinstance(meta, dict):
        raise HTTPException(status_code=404, detail="Run metadata not found.")
    public = _run_public(run_id, meta, run_dir)
    script = _read_json(run_dir / "script.json")
    public["script"] = script if isinstance(script, dict) else None
    return {"run": public}


@app.patch("/api/runs/{run_id}")
def api_update_run(run_id: str, payload: RunStateUpdateRequest) -> dict[str, Any]:
    """Persist editable project state without requiring a render."""
    cfg = get_config()
    run_dir = _run_dir(cfg, run_id)
    if not run_dir.is_dir():
        raise HTTPException(status_code=404, detail="Run not found.")
    meta = _load_run_meta(run_dir)
    if not meta:
        raise HTTPException(status_code=404, detail="Run metadata not found.")

    data = payload.model_dump(exclude_unset=True)
    if "topic" in data:
        meta["topic"] = (payload.topic or "").strip() or meta.get("topic") or ""
    if "title" in data:
        meta["title"] = (payload.title or "").strip() or meta.get("title") or ""
    if "mood" in data:
        meta["mood"] = (payload.mood or "").strip()
        if isinstance(meta.get("script"), dict):
            meta["script"]["mood"] = meta["mood"]
    if "lines" in data and payload.lines is not None:
        # Keep incomplete lines: autosave must work while the user is editing.
        meta["lines"] = _lines_payload(payload.lines)
    if "settings" in data and payload.settings is not None:
        meta["settings"] = payload.settings.model_dump()
    if "assets" in data and payload.assets is not None:
        current = meta.get("assets") if isinstance(meta.get("assets"), dict) else {}
        assets = dict(current)
        for kind in ("background", "music", "overlay"):
            if kind not in payload.assets:
                continue
            name = payload.assets.get(kind)
            if not name or str(name).strip().lower() in {"", "none", "null"}:
                assets[kind] = None
                continue
            safe = Path(str(name)).name
            if safe != name or safe in {".", ".."}:
                raise HTTPException(
                    status_code=400, detail=f"Invalid asset name: {name}"
                )
            assets[kind] = safe
        meta["assets"] = assets
    if "script_options" in data and payload.script_options is not None:
        opts = payload.script_options
        meta["script_options"] = {
            "tone": str(opts.get("tone", "") or "").strip(),
            "line_count": opts.get("line_count"),
            "audience": str(opts.get("audience", "") or "").strip(),
        }

    # Keep the standalone script.json in sync for older readers.
    script_path = run_dir / "script.json"
    script = _read_json(script_path)
    if isinstance(script, dict):
        script["topic"] = meta.get("topic", script.get("topic", ""))
        script["title"] = meta.get("title", script.get("title", ""))
        script["mood"] = meta.get("mood", script.get("mood", ""))
        if "lines" in data and isinstance(meta.get("lines"), list):
            script["lines"] = [
                {
                    "bengali": line.get("bengali", ""),
                    "urdu": line.get("urdu", ""),
                    "style": line.get("style", ""),
                }
                for line in meta["lines"]
            ]
        _write_json(script_path, script)

    _save_run_meta(run_dir, meta)
    return {"run": _run_public(run_id, meta, run_dir)}


def _delete_run_dir(run_dir: Path) -> None:
    """Remove a run directory, tolerating read-only files in older projects."""
    def handle_error(func: Any, path: str, exc_info: Any) -> None:  # noqa: ANN401
        try:
            Path(path).chmod(0o700)
        except OSError:
            pass
        func(path)

    try:
        shutil.rmtree(run_dir, onerror=handle_error)
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail=f"Could not delete project folder: {exc}"
        ) from exc


@app.delete("/api/runs/{run_id}")
def api_delete_run(run_id: str) -> dict[str, Any]:
    cfg = get_config()
    run_dir = _run_dir(cfg, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    if not run_dir.is_dir():
        raise HTTPException(status_code=400, detail="Run path is not a folder.")
    _delete_run_dir(run_dir)
    return {"deleted": run_id}


@app.post("/api/runs/{run_id}/delete")
def api_delete_run_post(run_id: str) -> dict[str, Any]:
    """Fallback for proxies/browsers that block HTTP DELETE."""
    return api_delete_run(run_id)


@app.get("/api/runs/{run_id}/video")
def api_get_run_video(run_id: str, download: bool = Query(default=False)) -> FileResponse:
    cfg = get_config()
    run_dir = _run_dir(cfg, run_id)
    video_path = run_dir / "final.mp4"
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Video not rendered yet.")
    return FileResponse(
        video_path,
        media_type="video/mp4",
        filename=f"{run_id}.mp4" if download else None,
        content_disposition_type="attachment" if download else "inline",
    )


@app.get("/api/runs/{run_id}/audio")
def api_get_run_audio(run_id: str) -> FileResponse:
    cfg = get_config()
    run_dir = _run_dir(cfg, run_id)
    audio_path = run_dir / "voiceover.mp3"
    if not audio_path.is_file():
        raise HTTPException(status_code=404, detail="No voiceover audio for this run.")
    return FileResponse(
        audio_path,
        media_type="audio/mpeg",
        content_disposition_type="inline",
    )


# ---------------------------------------------------------------------------
# Static mounts (must be added after API routes)
# ---------------------------------------------------------------------------

_cfg = get_config()
_cfg.ensure_dirs()
(_cfg.assets_dir / "backgrounds").mkdir(parents=True, exist_ok=True)
app.mount("/assets", StaticFiles(directory=str(_cfg.assets_dir)), name="assets")

if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")


@app.get("/api")
def api_root() -> dict[str, str]:
    return {"name": "Video Harness Studio API", "docs": "/docs"}
