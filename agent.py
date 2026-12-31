"""LLM agent that generates structured scripts for short vertical video Reels."""

from __future__ import annotations

import json
import os
import random
import re
from typing import Literal

from pydantic import BaseModel, Field

from config import AppConfig
from retry import RetryPolicy, retry_call
from speech_tags import (
    ALLOWED_SPEECH_TAGS,
    TAG_BOUNDARY_CHARS,
    TagToken,
    canonicalize_speech_tags,
    extract_speech_tags,
    has_speech_tags,
    iter_tag_tokens,
    strip_speech_tags,
    tag_boundary_issues,
    tag_metadata,
    tag_prompt_menu,
)

ProviderName = Literal["auto", "gemini", "openai"]

MIN_LINES = 4
MAX_LINES = 10
DEFAULT_LINE_RANGE = (6, 8)
MAX_LINE_CHARS = 90
MAX_TAGS_PER_LINE = 1
# 1 tag per 1-2 spoken lines, capped at 3 for a 6-8 line Reel.
MAX_TAGS_PER_SCRIPT = 3
MAX_STYLE_CHARS = 60
MAX_STYLE_WORDS = 8
MAX_MOOD_CHARS = 80

BENGALI_RE = re.compile(r"[\u0980-\u09FF]")
ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
# Bengali, Devanagari, Gurmukhi, Gujarati, Oriya, Tamil, Telugu, Kannada, Malayalam.
INDIC_RE = re.compile(
    r"[\u0900-\u0DFF]"
)
SPEECH_TAG_RE = re.compile(r"<([^<>]+)>")
STYLE_TEXT_RE = re.compile(r"^[A-Za-z0-9 ,.\-&'’/]+$")
# Kept for backwards compatibility with existing imports/tests.
TAG_TOKEN_RE = re.compile(r"<([^<>]+)>")
NON_TEXT_RE = re.compile(r"[^\w\s]", re.UNICODE)
WHITESPACE_RE = re.compile(r"\s+")


class VerseLine(BaseModel):
    """A single bilingual script line."""

    bengali: str = Field(min_length=1, description="Expressive Bengali line.")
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
    mood: str = Field(
        default="",
        description=(
            "Overall delivery mood and pace for the whole voiceover as a short "
            "English phrase, e.g. 'melancholic, slow and reflective'."
        ),
    )
    lines: list[VerseLine] = Field(min_length=MIN_LINES, max_length=MAX_LINES)
    bg_prompt: str = Field(
        min_length=1,
        description="Aesthetic visual background prompt matching the mood.",
    )


class ConceptIdea(BaseModel):
    """A single fresh video concept/topic returned by the LLM."""

    topic: str = Field(
        min_length=1,
        description=(
            "A fresh, specific Bengali video concept or emotional mood for a short "
            "vertical Reel script, 1-2 short phrases."
        ),
    )


_CONCEPT_DIRECTIONS = (
    "a quiet everyday object that carries a hidden memory",
    "a turning point in a long relationship",
    "a small moment of self-discovery during a daily routine",
    "a letter or message never sent",
    "the feeling of a city or season at an unusual hour",
    "a lesson learned from an elder or stranger",
    "an unexpected act of kindness between strangers",
    "a nostalgic childhood detail that still stings or comforts",
    "a metaphor from nature that mirrors a human emotion",
    "the contrast between who we were and who we became",
    "a simple habit that reveals loneliness or hope",
    "a moment of letting go and starting again",
)


def _build_prompt(
    topic: str,
    secondary_lang: str,
    tone: str = "",
    line_count: int | None = None,
    audience: str = "",
) -> str:
    if secondary_lang and secondary_lang.lower() != "none":
        secondary_instruction = (
            f"For each line, also provide a faithful, natural {secondary_lang} translation "
            f"in the `urdu` field. Write it only in {secondary_lang}'s native script — "
            f"never mix Bengali characters into the `urdu` field and never mix Arabic/Urdu "
            f"characters into the `bengali` field."
        )
    else:
        secondary_instruction = "Leave the `urdu` field as an empty string."

    if line_count:
        count = max(MIN_LINES, min(MAX_LINES, int(line_count)))
        count_instruction = f"Write exactly {count} lines."
    else:
        count_instruction = "Write 6 to 8 lines."

    tone_instruction = (
        f"Tone / mood: {tone.strip()}."
        if tone and tone.strip() and tone.strip().lower() != "auto"
        else "Tone / mood: choose the emotional tone that best fits the topic."
    )
    audience_instruction = (
        f"Target audience: {audience.strip()} — write so it resonates with them."
        if audience and audience.strip()
        else "Target audience: general social-media viewers."
    )

    return (
        f"You are an acclaimed Bengali scriptwriter and visual director.\n"
        f"Topic: {topic}\n"
        f"{tone_instruction}\n"
        f"{audience_instruction}\n\n"
        f"Write short, engaging, expressive Bengali script lines "
        f"suitable for a 9:16 vertical aesthetic Reel. {count_instruction}\n"
        f"Craft rules:\n"
        f"- Open with a strong hook line that stops the scroll.\n"
        f"- Build a clear emotional arc from the first line to the last; "
        f"the final line should land with a memorable, quotable close.\n"
        f"- Use concrete, vivid imagery (rain, night, breath, light, silence) rather than "
        f"abstract statements.\n"
        f"- Do not repeat the same phrase, rhyme or sentiment across lines.\n"
        f"- Keep every Bengali line short enough for a two-line subtitle: "
        f"at most about 60-70 Bengali characters per line.\n"
        f"{secondary_instruction}\n"
        f"Delivery direction workflow — work from the full script context:\n"
        f"1. First write all lines as a complete emotional arc, then decide one short "
        f"English `mood` for the whole voiceover (2-8 words, under {MAX_MOOD_CHARS} chars) "
        f"that matches the requested tone and topic.\n"
        f"2. Then review each line against that overall `mood` and its neighbours, and fill "
        f"the `style` field with a short English delivery direction (2-6 words, under "
        f"{MAX_STYLE_CHARS} chars) that fits that specific line's emotion. Example styles: "
        f"warm storytelling, playful teasing, tender and tearful, quiet anger, "
        f"breathless hope, intimate whisper. Style must never contradict the requested tone.\n"
        f"3. Only after the styles are set, add an inline vocal tag where the line truly "
        f"needs a momentary non-speech vocal moment or pause. Prefer `style` for sustained "
        f"delivery (whispering, breathless, crying, angry, pacing) and use tags only for "
        f"point-in-time bursts/pauses. Most lines should have no tag at all.\n"
        f"Speech tags — canonical angle brackets <tag>, English tag names only:\n"
        f"{tag_prompt_menu()}\n"
        f"Tag rules (strict):\n"
        f"- Use only the 40 tags listed above; never invent a tag or write a tag in Bengali/Urdu.\n"
        f"- At most one tag per line and at most {MAX_TAGS_PER_SCRIPT} tags in the whole script. "
        f"A tag is a reaction or pause, not decoration — if unsure, leave the line untagged.\n"
        f"- Avoid tags on the hook line and on the final quotable line unless clearly essential.\n"
        f"- Place a tag at a natural word or punctuation boundary, before or after a phrase; "
        f"never glue it inside a word and never place two tags next to each other (not even "
        f"with only punctuation between them).\n"
        f"- `whispering` / `whispers` / `heavy breath` describe sustained delivery: prefer the "
        f"`style` field (e.g. 'whispered and tense') unless the effect must start mid-line. "
        f"Use `whispers` for one short whispered phrase and `whispering` at the start of a "
        f"line/section for a sustained hush.\n"
        f"- Reaction tags (`laugh`, `chuckle`, `sigh`, `gasp`, `cough`, `tsk`, `snort`, etc.) "
        f"work best mid-line or at the end of a phrase where the speaker reacts. Pause tags "
        f"(`short pause`, `long pause`) belong at a phrase boundary, especially before a turn "
        f"or after a key word.\n"
        f"- Do not stack near-duplicate variants across the script (e.g. both `laugh` and "
        f"`laughter`, or both `sigh` and `sighs`); pick the single most accurate tag.\n"
        f"- Good placement: `বাতাস বলে, <short pause> শুনি কেউ?` (beat before the question) "
        f"and `<whispering> দরজার ওপাশে কেউ আছে...` (sustained hush at line start).\n"
        f"- Bad placement: `বাতা<sigh>স বলে <laugh> <breath>` (glued inside a word and "
        f"randomly stacked tags).\n"
        f"Also generate a short `title` and a vivid `bg_prompt` describing a moody, "
        f"cinematic, minimalist vertical background image (no text in image).\n"
        f"Return strictly valid JSON matching the requested schema."
    )


def _build_repair_prompt(prompt: str, script: ReelScript, issues: list[str]) -> str:
    issue_list = "\n".join(f"- {issue}" for issue in issues)
    return (
        f"{prompt}\n\n"
        f"Your previous response had these validation problems:\n{issue_list}\n\n"
        f"Previous response JSON:\n{json.dumps(script.model_dump(), ensure_ascii=False)}\n\n"
        f"Rewrite the script fixing every problem above. Keep what already works, "
        f"respect the requested line count and language scripts, and return strictly "
        f"valid JSON with the exact same schema."
    )


def _visible_bengali(text: str) -> str:
    return strip_speech_tags(text)


def _normalized_line(text: str) -> str:
    visible = strip_speech_tags(text)
    return WHITESPACE_RE.sub(" ", NON_TEXT_RE.sub("", visible)).strip().lower()


def _clean_direction(value: str) -> str:
    """Normalize an English delivery direction, stripping any inline tag fragments."""
    return _clean_text(strip_speech_tags(value or ""))


def _direction_issue(
    label: str,
    value: str,
    max_chars: int,
    max_words: int | None = None,
) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return f"{label} is empty."
    if has_speech_tags(raw):
        return f"{label} must not contain speech tags."
    cleaned = _clean_direction(raw)
    if not STYLE_TEXT_RE.match(cleaned):
        return f"{label} must be written in short English (Latin letters only)."
    if len(cleaned) > max_chars:
        return f"{label} is {len(cleaned)} characters; keep it under {max_chars}."
    if max_words is not None and len(cleaned.split()) > max_words:
        return (
            f"{label} uses {len(cleaned.split())} words; keep it to {max_words} or fewer."
        )
    return None


def _tag_boundary_issues(text: str) -> list[str]:
    """Find tags glued inside words, stacked, or written in non-canonical form."""
    return tag_boundary_issues(text)


def _tag_name(token: TagToken) -> str:
    return token.canonical or token.normalized


def _tag_issues(
    label: str,
    text: str,
    *,
    allow_unknown_hint: bool = True,
) -> list[str]:
    """Return validation issues for tags in one field, capped by caller."""
    issues: list[str] = []
    tokens = iter_tag_tokens(text or "")
    for token in tokens:
        if not token.canonical:
            hint = ""
            if allow_unknown_hint:
                hint = (
                    "; allowed tags are "
                    + ", ".join(f"<{tag}>" for tag in ALLOWED_SPEECH_TAGS)
                    + "."
                )
            issues.append(
                f"{label}: unsupported speech tag <{token.normalized}>{hint}"
            )
    return issues


def validate_script(
    script: ReelScript,
    secondary_lang: str = "Urdu",
    line_count: int | None = None,
) -> list[str]:
    """Return human-readable validation issues (empty list means the script is good)."""
    issues: list[str] = []
    wants_secondary = bool(
        secondary_lang and secondary_lang.strip().lower() != "none"
    )

    if not script.title.strip():
        issues.append("The title is empty.")
    elif has_speech_tags(script.title):
        issues.append("The title must not contain speech tags.")
    if not script.bg_prompt.strip():
        issues.append("The background image prompt is empty.")
    mood_issue = _direction_issue("The overall mood", script.mood, MAX_MOOD_CHARS)
    if mood_issue:
        issues.append(mood_issue)

    if line_count is not None and len(script.lines) != line_count:
        issues.append(
            f"Expected exactly {line_count} lines, but got {len(script.lines)}."
        )

    seen: dict[str, int] = {}
    total_tags = 0
    for idx, line in enumerate(script.lines, start=1):
        bengali = line.bengali.strip()
        urdu = line.urdu.strip()
        style_issue = _direction_issue(
            f"Line {idx}: delivery style",
            line.style,
            MAX_STYLE_CHARS,
            MAX_STYLE_WORDS,
        )
        if style_issue:
            issues.append(style_issue + ("." if not style_issue.endswith(".") else ""))
        if not bengali:
            issues.append(f"Line {idx}: Bengali text is empty.")
            continue

        raw_tags = iter_tag_tokens(bengali)
        bad_tags = [token for token in raw_tags if not token.canonical]
        if bad_tags:
            allowed_hint = ", ".join(f"<{tag}>" for tag in ALLOWED_SPEECH_TAGS)
            for token in bad_tags:
                issues.append(
                    f"Line {idx}: unsupported speech tag <{token.normalized}>; "
                    f"allowed tags are {allowed_hint}."
                )
        if len(raw_tags) > MAX_TAGS_PER_LINE:
            issues.append(
                f"Line {idx}: uses {len(raw_tags)} speech tags; at most "
                f"{MAX_TAGS_PER_LINE} per line is allowed."
            )
        for boundary_issue in _tag_boundary_issues(bengali):
            issues.append(f"Line {idx}: {boundary_issue}.")
        total_tags += len(raw_tags)

        if ARABIC_RE.search(bengali):
            issues.append(
                f"Line {idx}: Bengali line contains Arabic/Urdu script characters."
            )

        visible = _visible_bengali(bengali)
        if len(visible) > MAX_LINE_CHARS:
            issues.append(
                f"Line {idx}: Bengali line is {len(visible)} characters; keep it "
                f"under {MAX_LINE_CHARS} characters for subtitle pacing."
            )

        if has_speech_tags(urdu):
            issues.append(
                f"Line {idx}: {secondary_lang} translation must not contain speech tags."
            )

        if wants_secondary:
            if not urdu:
                issues.append(f"Line {idx}: {secondary_lang} translation is empty.")
            elif INDIC_RE.search(urdu):
                issues.append(
                    f"Line {idx}: {secondary_lang} translation contains "
                    f"Bengali/Indic script characters."
                )
        elif urdu:
            issues.append(
                f"Line {idx}: `urdu` must be empty when secondary language is none."
            )

        key = _normalized_line(bengali)
        if key and key in seen:
            issues.append(
                f"Line {idx}: duplicates line {seen[key]}; every line must be unique."
            )
        elif key:
            seen[key] = idx

    if total_tags > MAX_TAGS_PER_SCRIPT:
        issues.append(
            f"Script uses {total_tags} speech tags; at most {MAX_TAGS_PER_SCRIPT} "
            f"in the whole script is allowed."
        )

    return issues


def lint_script(script: ReelScript) -> list[str]:
    """Non-blocking quality hints for tag usage (never triggers LLM repair)."""
    warnings: list[str] = []
    all_tags: list[str] = []
    last = len(script.lines)
    for idx, line in enumerate(script.lines, start=1):
        tags = extract_speech_tags(line.bengali)
        all_tags.extend(tags)
        if not tags:
            continue
        if idx == 1 or idx == last:
            label = "hook" if idx == 1 else "final"
            warnings.append(
                f"Line {idx}: tag <{tags[0]}> on the {label} line — keep it only if essential."
            )
        for tag in tags:
            meta = tag_metadata(tag)
            if meta and meta.get("sustained"):
                warnings.append(
                    f"Line {idx}: <{tag}> is a sustained delivery; the style field is "
                    f"usually more reliable for a whole line."
                )
    duplicate_groups = (
        {"laugh", "laughter"},
        {"chuckle", "chuckles"},
        {"sigh", "sighs"},
        {"whispering", "whispers"},
    )
    used = set(all_tags)
    for group in duplicate_groups:
        present = sorted(group & used)
        if len(present) > 1:
            warnings.append(
                "Script mixes near-duplicate tags "
                + " and ".join(f"<{tag}>" for tag in present)
                + "; pick one variant."
            )
    return warnings


def _valid_direction_or_empty(
    value: str,
    max_chars: int,
    max_words: int | None = None,
) -> str:
    cleaned = _clean_direction(value)
    if not cleaned:
        return ""
    issue = _direction_issue("direction", value, max_chars, max_words)
    return "" if issue else cleaned


def _clean_text(text: str) -> str:
    return WHITESPACE_RE.sub(" ", text).strip()


def cleanup_script(
    script: ReelScript,
    secondary_lang: str = "Urdu",
) -> ReelScript:
    """Deterministically remove unsupported tags and cross-script characters."""
    wants_secondary = bool(
        secondary_lang and secondary_lang.strip().lower() != "none"
    )
    cleaned_lines: list[VerseLine] = []
    seen: set[str] = set()
    tags_used = 0
    for line in script.lines:
        bengali = line.bengali or ""
        tokens = iter_tag_tokens(bengali)

        # Keep at most one known, boundary-safe tag per line, within script budget.
        kept_tags: list[str] = []
        pieces: list[str] = []
        cursor = 0
        for token in tokens:
            pieces.append(bengali[cursor : token.start])
            at_boundary = True
            before = bengali[token.start - 1] if token.start > 0 else ""
            after = bengali[token.end] if token.end < len(bengali) else ""
            if (before and before not in TAG_BOUNDARY_CHARS) or (
                after and after not in TAG_BOUNDARY_CHARS
            ):
                at_boundary = False
            # Also drop a tag that would sit directly beside another kept tag.
            if (
                token.canonical
                and at_boundary
                and tags_used + len(kept_tags) < MAX_TAGS_PER_SCRIPT
                and not kept_tags
            ):
                kept_tags.append(token.canonical)
                pieces.append(f" <{token.canonical}> ")
            else:
                pieces.append(" ")
            cursor = token.end
        pieces.append(bengali[cursor:])
        bengali = "".join(pieces)
        bengali = ARABIC_RE.sub("", bengali)
        bengali = _clean_text(bengali)
        tags_used += len(kept_tags)
        if not _visible_bengali(bengali):
            continue

        urdu = strip_speech_tags(line.urdu or "")
        if wants_secondary:
            urdu = INDIC_RE.sub("", urdu)
            urdu = _clean_text(urdu)
        else:
            urdu = ""

        key = _normalized_line(bengali)
        if key and key in seen:
            continue
        if key:
            seen.add(key)

        cleaned_lines.append(
            VerseLine(
                bengali=bengali,
                urdu=urdu,
                style=_valid_direction_or_empty(
                    line.style, MAX_STYLE_CHARS, MAX_STYLE_WORDS
                ),
            )
        )

    if len(cleaned_lines) < MIN_LINES:
        # Cleanup must never produce a script that violates the schema.
        cleaned_lines = list(script.lines)

    return ReelScript(
        topic=script.topic,
        title=strip_speech_tags(script.title),
        mood=_valid_direction_or_empty(script.mood, MAX_MOOD_CHARS),
        lines=cleaned_lines,
        bg_prompt=script.bg_prompt.strip(),
    )


def _llm_retry_policy(config: AppConfig) -> RetryPolicy:
    return RetryPolicy(
        max_retries=config.llm_max_retries,
        base_delay=config.llm_retry_base_delay_sec,
        max_delay=config.llm_retry_max_delay_sec,
        jitter=config.llm_retry_jitter,
    )


def _gemini_http_options(types, config: AppConfig):
    return types.HttpOptions(timeout=config.gemini_timeout_ms)


def _call_with_retry(fn, config: AppConfig, *, label: str):
    return retry_call(
        fn,
        policy=_llm_retry_policy(config),
        label=label,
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

    client = genai.Client(
        api_key=api_key,
        http_options=_gemini_http_options(types, config),
    )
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
    client_kwargs = {"api_key": api_key, "timeout": config.llm_timeout_sec}
    if base_url:
        client_kwargs["base_url"] = base_url
    client = OpenAI(**client_kwargs)
    target_model = model or config.openai_model
    messages = [
        {
            "role": "system",
            "content": (
                "You generate structured JSON scripts for short vertical video Reels. "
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


def _call_provider(
    resolved: str,
    prompt: str,
    config: AppConfig,
    model: str | None,
) -> ReelScript:
    if resolved == "gemini":
        return _call_with_retry(
            lambda: _call_gemini(prompt, config, model=model),
            config,
            label="Gemini script generation",
        )
    return _call_with_retry(
        lambda: _call_openai(prompt, config, model=model),
        config,
        label="OpenAI script generation",
    )


def generate_script_checked(
    topic: str,
    config: AppConfig,
    provider: ProviderName = "auto",
    model: str | None = None,
    secondary_lang: str = "Urdu",
    tone: str = "",
    line_count: int | None = None,
    audience: str = "",
) -> tuple[ReelScript, list[str]]:
    """Generate a validated script, with one repair retry and deterministic cleanup.

    Returns the script plus any residual warnings after repair/cleanup.
    """
    resolved = _resolve_provider(provider, config)
    expected_count = (
        max(MIN_LINES, min(MAX_LINES, int(line_count))) if line_count else None
    )
    prompt = _build_prompt(
        topic,
        secondary_lang,
        tone=tone,
        line_count=expected_count,
        audience=audience,
    )
    script = _call_provider(resolved, prompt, config, model)
    issues = validate_script(script, secondary_lang, expected_count)
    if not issues:
        return script, lint_script(script)

    # One automatic repair retry with the validation issues fed back to the LLM.
    try:
        repaired = _call_provider(
            resolved,
            _build_repair_prompt(prompt, script, issues),
            config,
            model,
        )
        script = repaired
    except Exception:
        # If the repair call itself fails, keep the original and clean it up.
        pass

    remaining = validate_script(script, secondary_lang, expected_count)
    if remaining:
        script = cleanup_script(script, secondary_lang)
        remaining = validate_script(script, secondary_lang, expected_count)
    warnings = remaining + [w for w in lint_script(script) if w not in remaining]
    return script, warnings


def generate_script(
    topic: str,
    config: AppConfig,
    provider: ProviderName = "auto",
    model: str | None = None,
    secondary_lang: str = "Urdu",
    tone: str = "",
    line_count: int | None = None,
    audience: str = "",
) -> ReelScript:
    """Generate a validated ReelScript (4-10 Bengali lines + secondary + bg_prompt)."""
    script, _warnings = generate_script_checked(
        topic=topic,
        config=config,
        provider=provider,
        model=model,
        secondary_lang=secondary_lang,
        tone=tone,
        line_count=line_count,
        audience=audience,
    )
    return script


def _build_concept_prompt(
    tone: str = "",
    audience: str = "",
    avoid: str = "",
) -> str:
    direction = random.choice(_CONCEPT_DIRECTIONS)
    parts = [
        "You are a creative director for short vertical Bengali-language video Reels.",
        "Invent ONE fresh, specific video concept — the central topic or emotional mood — "
        "that would make a compelling 6-8 line poetic Reel script.",
        "Write the concept in natural Bengali (Bengali script) as 1-2 short phrases, "
        "at most 120 characters.",
        "Make it concrete and evocative so it suggests a story, not a generic category.",
        "Do not include quotes, numbering, explanation, hashtags, or emojis.",
        f"Creative direction (use as loose inspiration, be original): {direction}.",
        "Return only a JSON object with a `topic` field, for example "
        '{"topic": "একাকীত্ব ও রাতের নীরবতা"}.',
    ]
    if tone and tone.strip() and tone.strip().lower() != "auto":
        parts.append(f"Match this tone: {tone.strip()}.")
    if audience and audience.strip():
        parts.append(f"Written for this audience: {audience.strip()}.")
    if avoid and avoid.strip():
        parts.append(
            f"Avoid repeating or closely resembling the current topic: {avoid.strip()}."
        )
    return "\n".join(parts)


def _sanitize_concept(raw: str) -> str:
    text = re.sub(r"\s+", " ", (raw or "").strip()).strip("\"'“”‘’`")
    if len(text) > 160:
        text = text[:160].rsplit(" ", 1)[0].rstrip(" ,.-")
    return text


def _call_concept_gemini(prompt: str, config: AppConfig, model: str | None = None) -> ConceptIdea:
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

    client = genai.Client(
        api_key=api_key,
        http_options=_gemini_http_options(types, config),
    )
    response = client.models.generate_content(
        model=model or config.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ConceptIdea,
            temperature=1.0,
        ),
    )
    raw = response.text or ""
    return ConceptIdea.model_validate_json(raw)


def _call_concept_openai(prompt: str, config: AppConfig, model: str | None = None) -> ConceptIdea:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise ImportError("openai is not installed. Run: pip install openai") from exc

    api_key = config.openai_api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    base_url = config.openai_base_url or os.getenv("OPENAI_BASE_URL") or None
    client_kwargs = {"api_key": api_key, "timeout": config.llm_timeout_sec}
    if base_url:
        client_kwargs["base_url"] = base_url
    client = OpenAI(**client_kwargs)
    target_model = model or config.openai_model
    messages = [
        {
            "role": "system",
            "content": (
                "You generate fresh video concepts for short vertical Reels. "
                "Return only a valid JSON object matching this schema: "
                f"{json.dumps(ConceptIdea.model_json_schema())}"
            ),
        },
        {"role": "user", "content": prompt},
    ]

    try:
        response = client.beta.chat.completions.parse(
            model=target_model,
            messages=messages,
            response_format=ConceptIdea,
            temperature=1.0,
        )
        parsed = response.choices[0].message.parsed
        if parsed is not None:
            return parsed
        raw = response.choices[0].message.content or "{}"
        return ConceptIdea.model_validate(_extract_json_object(raw))
    except Exception:
        response = client.chat.completions.create(
            model=target_model,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=1.0,
        )
        raw = response.choices[0].message.content or "{}"
        return ConceptIdea.model_validate(_extract_json_object(raw))


def generate_concept(
    config: AppConfig,
    provider: ProviderName = "auto",
    model: str | None = None,
    tone: str = "",
    audience: str = "",
    avoid: str = "",
) -> str:
    """Generate a fresh random video concept (topic/mood) with the LLM."""
    resolved = _resolve_provider(provider, config)
    prompt = _build_concept_prompt(tone=tone, audience=audience, avoid=avoid)
    if resolved == "gemini":
        idea = _call_with_retry(
            lambda: _call_concept_gemini(prompt, config, model=model),
            config,
            label="Gemini concept generation",
        )
    else:
        idea = _call_with_retry(
            lambda: _call_concept_openai(prompt, config, model=model),
            config,
            label="OpenAI concept generation",
        )
    topic = _sanitize_concept(idea.topic)
    if not topic:
        raise RuntimeError("The model returned an empty concept. Try again.")
    return topic
