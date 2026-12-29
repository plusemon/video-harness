"""LLM agent that generates structured emotional poetry scripts."""

from __future__ import annotations

import json
import os
from typing import Literal

from pydantic import BaseModel, Field

from config import AppConfig

ProviderName = Literal["auto", "gemini", "openai"]


class VerseLine(BaseModel):
    """A single bilingual quote/poetry line."""

    bengali: str = Field(min_length=1, description="Poetic Bengali line.")
    urdu: str = Field(
        default="",
        description="Parallel emotional translation in Urdu (or secondary language).",
    )
    style: str = Field(
        default="",
        description=(
            "Short English delivery direction for the voice actor, e.g. "
            "'warm, slow storytelling' or 'tender and tearful'. Empty means plain TTS."
        ),
    )


class ReelScript(BaseModel):
    """Structured script returned by the LLM."""

    topic: str
    title: str
    lines: list[VerseLine] = Field(min_length=6, max_length=8)
    bg_prompt: str = Field(
        min_length=1,
        description="Aesthetic visual background prompt matching the mood.",
    )


def _build_prompt(topic: str, secondary_lang: str) -> str:
    secondary_instruction = (
        f"For each line, also provide a faithful, poetic {secondary_lang} translation in the `urdu` field."
        if secondary_lang and secondary_lang.lower() != "none"
        else "Leave the `urdu` field as an empty string."
    )
    return (
        f"You are an acclaimed Bengali poet and visual director.\n"
        f"Topic: {topic}\n\n"
        f"Write 6 to 8 short, deeply emotional, rhythmic Bengali poetry/quote lines "
        f"suitable for a 9:16 vertical aesthetic Reel.\n"
        f"{secondary_instruction}\n"
        f"For every line also fill the `style` field with a short English delivery "
        f"direction (2-6 words) that fits that specific line's emotion, for example: "
        f"warm storytelling, playful teasing, tender and tearful, quiet anger, "
        f"breathless hope, intimate whisper.\n"
        f"Only when a line truly needs a non-speech vocal moment, add one Gemini inline "
        f"tag inside that line's `bengali` text: <laugh>, <sigh>, <short pause> or <breath>. "
        f"Most lines should have no tag at all. Tags are stripped from subtitles.\n"
        f"Also generate a short `title` and a vivid `bg_prompt` describing a moody, "
        f"cinematic, minimalist vertical background image (no text in image).\n"
        f"Return strictly valid JSON matching the requested schema."
    )


def _resolve_provider(provider: ProviderName, config: AppConfig) -> str:
    if provider in ("gemini", "openai"):
        return provider
    if config.gemini_api_key or os.getenv("GEMINI_API_KEY"):
        return "gemini"
    if config.openai_api_key or os.getenv("OPENAI_API_KEY"):
        return "openai"
    raise RuntimeError(
        "No LLM API key found. Set GEMINI_API_KEY or OPENAI_API_KEY in .env."
    )


def _call_gemini(prompt: str, config: AppConfig, model: str | None = None) -> ReelScript:
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise ImportError(
            "google-genai is not installed. Run: pip install google-genai"
        ) from exc

    api_key = config.gemini_api_key or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model or config.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ReelScript,
            temperature=0.85,
        ),
    )
    raw = response.text or ""
    return ReelScript.model_validate_json(raw)


def _extract_json_object(raw: str) -> dict:
    """Parse a JSON object from an LLM response, stripping markdown fences if present."""
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text or "{}")


def _call_openai(prompt: str, config: AppConfig, model: str | None = None) -> ReelScript:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise ImportError("openai is not installed. Run: pip install openai") from exc

    api_key = config.openai_api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    base_url = config.openai_base_url or os.getenv("OPENAI_BASE_URL") or None
    client = OpenAI(api_key=api_key, base_url=base_url) if base_url else OpenAI(api_key=api_key)
    target_model = model or config.openai_model
    messages = [
        {
            "role": "system",
            "content": (
                "You generate structured JSON poetry scripts for short vertical videos. "
                "Return only a valid JSON object matching this schema: "
                f"{json.dumps(ReelScript.model_json_schema())}"
            ),
        },
        {"role": "user", "content": prompt},
    ]

    try:
        response = client.beta.chat.completions.parse(
            model=target_model,
            messages=messages,
            response_format=ReelScript,
            temperature=0.85,
        )
        parsed = response.choices[0].message.parsed
        if parsed is not None:
            return parsed
        raw = response.choices[0].message.content or "{}"
        return ReelScript.model_validate(_extract_json_object(raw))
    except Exception:
        # Many OpenAI-compatible providers don't support beta structured parse()
        response = client.chat.completions.create(
            model=target_model,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.85,
        )
        raw = response.choices[0].message.content or "{}"
        return ReelScript.model_validate(_extract_json_object(raw))


def generate_script(
    topic: str,
    config: AppConfig,
    provider: ProviderName = "auto",
    model: str | None = None,
    secondary_lang: str = "Urdu",
) -> ReelScript:
    """Generate a validated ReelScript (6-8 Bengali lines + secondary + bg_prompt)."""
    resolved = _resolve_provider(provider, config)
    prompt = _build_prompt(topic, secondary_lang)
    if resolved == "gemini":
        return _call_gemini(prompt, config, model=model)
    return _call_openai(prompt, config, model=model)
