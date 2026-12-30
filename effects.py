"""Background cinematic motion presets and deterministic auto selection."""

from __future__ import annotations

AUTO_EFFECT = "auto"
OFF_EFFECT = "off"
CLASSIC_KEN_BURNS_EFFECT = "classic_ken_burns"
DEFAULT_AUTO_EFFECT = "slow_push"

# Ordered catalog used by the renderer, API and Studio UI.
BACKGROUND_EFFECTS: list[dict[str, str]] = [
    {
        "id": "auto",
        "label": "Auto (follows mood)",
        "description": "Picks a motion preset from the script's mood.",
    },
    {
        "id": "off",
        "label": "Off — static",
        "description": "No camera movement; the background stays still.",
    },
    {
        "id": "classic_ken_burns",
        "label": "Classic Ken Burns",
        "description": "Gentle zoom toward the centre, then holds.",
    },
    {
        "id": "slow_push",
        "label": "Slow Push-In",
        "description": "Calm, continuous zoom toward the centre.",
    },
    {
        "id": "pull_back",
        "label": "Pull-Back Reveal",
        "description": "Starts close and slowly reveals the full frame.",
    },
    {
        "id": "pan_left",
        "label": "Pan Left",
        "description": "A slow, steady glide across the frame.",
    },
    {
        "id": "pan_right",
        "label": "Pan Right",
        "description": "A slow, steady glide in the opposite direction.",
    },
    {
        "id": "diagonal_drift",
        "label": "Diagonal Drift",
        "description": "A gentle diagonal glide with light zoom.",
    },
    {
        "id": "breathing_zoom",
        "label": "Breathing Zoom",
        "description": "A very slow zoom in and out, like breathing.",
    },
]

BACKGROUND_EFFECT_IDS = tuple(item["id"] for item in BACKGROUND_EFFECTS)

# First matching bucket wins; put calmer moods before intense keywords so a
# phrase such as "calm after the storm" stays calm.
MOOD_EFFECT_RULES: list[dict[str, object]] = [
    {
        "mood": "calm",
        "keywords": ["calm", "peaceful", "serene", "gentle", "quiet", "silent", "soft"],
        "effect": "slow_push",
    },
    {
        "mood": "sad",
        "keywords": [
            "sad",
            "melanchol",
            "lonely",
            "loneliness",
            "longing",
            "grief",
            "heartbreak",
            "lost",
            "sorrow",
        ],
        "effect": "pan_left",
    },
    {
        "mood": "hopeful",
        "keywords": ["hope", "hopeful", "love", "romantic", "joy", "uplifting", "warm"],
        "effect": "pull_back",
    },
    {
        "mood": "intense",
        "keywords": [
            "intense",
            "angry",
            "anger",
            "anxious",
            "anxiety",
            "fear",
            "dramatic",
            "storm",
            "chaos",
            "urgent",
        ],
        "effect": "classic_ken_burns",
    },
    {
        "mood": "dreamy",
        "keywords": ["dream", "mysterious", "ethereal", "reflective", "surreal", "magical"],
        "effect": "breathing_zoom",
    },
    {
        "mood": "nostalgic",
        "keywords": ["nostalg", "wistful", "memory", "remember", "yearning", "bittersweet"],
        "effect": "pan_right",
    },
    {
        "mood": "epic",
        "keywords": ["epic", "triumph", "confident", "rebel", "heroic", "triumphant"],
        "effect": "diagonal_drift",
    },
]


def resolve_background_effect(effect: str | None, mood: str = "") -> str:
    """Resolve ``auto`` to a concrete preset using a deterministic mood map.

    Unknown presets fall back to auto so old or hand-edited configs never break
    a render. Mood matching is case-insensitive and keyword-based.
    """
    wanted = (effect or AUTO_EFFECT).strip().lower()
    if wanted not in BACKGROUND_EFFECT_IDS:
        wanted = AUTO_EFFECT
    if wanted != AUTO_EFFECT:
        return wanted

    text = (mood or "").strip().lower()
    if text:
        for rule in MOOD_EFFECT_RULES:
            if any(str(keyword) in text for keyword in rule["keywords"]):
                return str(rule["effect"])
    return DEFAULT_AUTO_EFFECT


def effect_label(effect: str) -> str:
    for item in BACKGROUND_EFFECTS:
        if item["id"] == effect:
            return item["label"]
    return effect


def effect_catalog_public() -> list[dict[str, str]]:
    """Copy of the catalog safe to send to the browser."""
    return [dict(item) for item in BACKGROUND_EFFECTS]


def mood_rules_public() -> list[dict[str, object]]:
    """Mood map for the browser preview (same order as the backend)."""
    return [
        {
            "mood": rule["mood"],
            "keywords": list(rule["keywords"]),
            "effect": rule["effect"],
        }
        for rule in MOOD_EFFECT_RULES
    ]

