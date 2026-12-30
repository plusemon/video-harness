"""LLM agent that generates structured emotional poetry scripts."""

from __future__ import annotations

import json
import os
import re
from typing import Literal

from pydantic import BaseModel, Field

from config import AppConfig

ProviderName = Literal["auto", "gemini", "openai"]

MIN_LINES = 4
MAX_LINES = 10
DEFAULT_LINE_RANGE = (6, 8)
MAX_LINE_CHARS = 90
MAX_TAGS_PER_LINE = 1
MAX_TAGS_PER_SCRIPT = 2
# Verify this list against the current Gemini TTS audio-tag documentation
# whenever the TTS model is upgraded.
ALLOWED_SPEECH_TAGS = ("laugh", "sigh", "short pause", "breath")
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
TAG_TOKEN_RE = re.compile(r"<([^<>]+)>")
TAG_BOUNDARY_CHARS = set(" \t\r\n.,;:!?।؛،…—–-()[]{}\"'“”‘’/")
NON_TEXT_RE = re.compile(r"[^\w\s]", re.UNICODE)
WHITESPACE_RE = re.compile(r"\s+")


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


def _build_prompt(
    topic: str,
    secondary_lang: str,
    tone: str = "",
    line_count: int | None = None,
    audience: str = "",
) -> str:
    if secondary_lang and secondary_lang.lower() != "none":
        secondary_instruction = (
            f"For each line, also provide a faithful, poetic {secondary_lang} translation "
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
        f"You are an acclaimed Bengali poet and visual director.\n"
        f"Topic: {topic}\n"
        f"{tone_instruction}\n"
        f"{audience_instruction}\n\n"
        f"Write short, deeply emotional, rhythmic Bengali poetry/quote lines "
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
        f"needs a non-speech vocal moment. Prefer `style` over inline tags; most lines "
        f"should have no tag at all.\n"
        f"Speech tags: use only <laugh>, <sigh>, <short pause> or <breath>. At most one tag "
        f"per line and at most two tags in the whole script. Tags are stripped from subtitles, "
        f"so never put words inside a tag. Rules:\n"
        f"- Avoid tags on the hook line and on the final quotable line unless clearly essential.\n"
        f"- <laugh> only on light, playful or ironic lines; <sigh> only for grief, "
        f"resignation or relief; <breath> only for exhaustion, intimacy or hesitation; "
        f"<short pause> only for a deliberate dramatic beat before or after a key phrase.\n"
        f"- Place a tag at a natural word or punctuation boundary, before or after a pause; "
        f"never inside a word, never two adjacent tags, and never mid-phrase without a pause.\n"
        f"- Good placement: `বাতাস বলে, <short pause> শুনি কেউ?` (beat before the question).\n"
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
    return SPEECH_TAG_RE.sub("", text).strip()


def _normalized_line(text: str) -> str:
    visible = SPEECH_TAG_RE.sub("", text)
    return WHITESPACE_RE.sub(" ", NON_TEXT_RE.sub("", visible)).strip().lower()


def _clean_direction(value: str) -> str:
    """Normalize an English delivery direction, stripping any inline tag fragments."""
    return _clean_text(SPEECH_TAG_RE.sub(" ", value or ""))


def _direction_issue(
    label: str,
    value: str,
    max_chars: int,
    max_words: int | None = None,
) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return f"{label} is empty."
    if SPEECH_TAG_RE.search(raw):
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
    """Find tags glued inside words or stacked directly next to each other."""
    issues: list[str] = []
    matches = list(TAG_TOKEN_RE.finditer(text))
    for pos, match in enumerate(matches):
        tag = match.group(1).strip().lower()
        before = text[match.start() - 1] if match.start() > 0 else ""
        after = text[match.end()] if match.end() < len(text) else ""
        if (before and before not in TAG_BOUNDARY_CHARS) or (
            after and after not in TAG_BOUNDARY_CHARS
        ):
            issues.append(
                f"speech tag <{tag}> must sit at a word or punctuation boundary, "
                f"not glued inside a word"
            )
        if pos > 0:
            prev = matches[pos - 1]
            gap = text[prev.end() : match.start()]
            if gap.strip() in ("", ">", "<"):
                issues.append(f"speech tags <{prev.group(1).strip().lower()}> and <{tag}> are adjacent")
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

        raw_tags = [tag.strip().lower() for tag in SPEECH_TAG_RE.findall(bengali)]
        bad_tags = [tag for tag in raw_tags if tag not in ALLOWED_SPEECH_TAGS]
        for tag in bad_tags:
            issues.append(
                f"Line {idx}: unsupported speech tag <{tag}>; allowed tags are "
                + ", ".join(f"<{t}>" for t in ALLOWED_SPEECH_TAGS)
                + "."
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
        bengali = line.bengali

        # Drop unsupported tags, keep allowed ones only once per line and within budget.
        kept_tags: list[str] = []

        def replace_tag(match: re.Match[str]) -> str:
            tag = match.group(1).strip().lower()
            text = match.string
            before = text[match.start() - 1] if match.start() > 0 else ""
            after = text[match.end()] if match.end() < len(text) else ""
            at_boundary = (not before or before in TAG_BOUNDARY_CHARS) and (
                not after or after in TAG_BOUNDARY_CHARS
            )
            if (
                tag in ALLOWED_SPEECH_TAGS
                and at_boundary
                and tags_used < MAX_TAGS_PER_SCRIPT
                and not kept_tags
            ):
                kept_tags.append(tag)
                return f" <{tag}> "
            return ""

        bengali = SPEECH_TAG_RE.sub(replace_tag, bengali)
        tags_used += len(kept_tags)
        bengali = ARABIC_RE.sub("", bengali)
        bengali = _clean_text(bengali)
        if not SPEECH_TAG_RE.sub("", bengali).strip():
            continue

        urdu = line.urdu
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
        title=script.title.strip(),
        mood=_valid_direction_or_empty(script.mood, MAX_MOOD_CHARS),
        lines=cleaned_lines,
        bg_prompt=script.bg_prompt.strip(),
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


def _call_provider(
    resolved: str,
    prompt: str,
    config: AppConfig,
    model: str | None,
) -> ReelScript:
    if resolved == "gemini":
        return _call_gemini(prompt, config, model=model)
    return _call_openai(prompt, config, model=model)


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
        return script, []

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
    return script, remaining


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
