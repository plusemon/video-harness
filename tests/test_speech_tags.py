"""Tests for the shared speech-tag registry, parser and canonicalization."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from speech_tags import (
    ALLOWED_SPEECH_TAGS,
    canonicalize_speech_tags,
    category_list,
    extract_speech_tags,
    iter_tag_tokens,
    normalize_tag,
    pause_seconds,
    public_registry,
    strip_speech_tags,
    tag_boundary_issues,
    tag_prompt_menu,
    tag_registry,
)


class TestSpeechTagRegistry(unittest.TestCase):
    def test_registry_has_all_40_official_tags_and_six_categories(self) -> None:
        self.assertEqual(len(ALLOWED_SPEECH_TAGS), 40)
        self.assertEqual(len(set(ALLOWED_SPEECH_TAGS)), 40)
        self.assertEqual(len(category_list()), 6)
        self.assertEqual(len(tag_registry()), 40)
        for expected in (
            "cheer",
            "laugh",
            "sob",
            "tsk",
            "heavy breath",
            "throat-clearing",
            "whispers",
            "long pause",
        ):
            self.assertIn(expected, ALLOWED_SPEECH_TAGS)

    def test_aliases_and_normalization(self) -> None:
        self.assertEqual(normalize_tag("Heavy-Breath"), "heavy breath")
        self.assertEqual(normalize_tag("THROAT CLEARING"), "throat-clearing")
        self.assertEqual(normalize_tag("whisper"), "whispering")
        self.assertEqual(normalize_tag("nope"), None)

    def test_prompt_menu_contains_every_tag(self) -> None:
        menu = tag_prompt_menu()
        for tag in ALLOWED_SPEECH_TAGS:
            self.assertIn(f"<{tag}>", menu)
        self.assertIn("Laughter & Joy", menu)
        self.assertIn("Physical Sounds & Pauses", menu)

    def test_public_registry_is_serializable(self) -> None:
        payload = public_registry()
        self.assertEqual(len(payload["tags"]), 40)
        self.assertIn("categories", payload)


class TestSpeechTagParsing(unittest.TestCase):
    def test_both_syntaxes_canonicalize_and_strip(self) -> None:
        text = "বাতাস [Sigh] বলে, <heavy-breath> শুনি [unknown] <whisper>"
        self.assertEqual(
            canonicalize_speech_tags(text),
            "বাতাস <sigh> বলে, <heavy breath> শুনি [unknown] <whispering>",
        )
        self.assertEqual(strip_speech_tags(text), "বাতাস বলে, শুনি [unknown]")

    def test_unknown_angle_is_reported_but_unknown_square_is_text(self) -> None:
        tokens = iter_tag_tokens("এক <bogus> দুই [notatag] তিন [laugh]")
        self.assertEqual([token.normalized for token in tokens], ["bogus", "laugh"])
        self.assertIsNone(tokens[0].canonical)
        self.assertEqual(tokens[1].canonical, "laugh")

    def test_extract_ignores_unknown_and_keeps_order(self) -> None:
        self.assertEqual(
            extract_speech_tags("এক [Giggle] দুই <tsk> তিন <bogus>"),
            ["giggle", "tsk"],
        )

    def test_adjacent_tags_are_rejected_even_with_punctuation(self) -> None:
        issues = tag_boundary_issues("শব্দ <laugh>, <breath> শেষ")
        self.assertTrue(any("adjacent" in issue for issue in issues))
        self.assertEqual(tag_boundary_issues("শব্দ <laugh>, শেষ"), [])

    def test_pause_seconds(self) -> None:
        self.assertEqual(pause_seconds("short pause"), 0.25)
        self.assertEqual(pause_seconds("long-pause"), 0.7)
        self.assertEqual(pause_seconds("laugh"), 0.0)


if __name__ == "__main__":
    unittest.main()
