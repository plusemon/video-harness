"""Tests for script generation options, validation, repair and cleanup."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from agent import (
    ReelScript,
    VerseLine,
    _build_prompt,
    cleanup_script,
    generate_script,
    generate_script_checked,
    validate_script,
)
from config import AppConfig
from server import ScriptGenerateRequest, api_generate_script


def _make_config(tmp: Path) -> AppConfig:
    cfg = AppConfig(
        assets_dir=tmp / "assets",
        bgm_dir=tmp / "assets" / "bg_music",
        overlays_dir=tmp / "assets" / "overlays",
        output_dir=tmp / "output",
        temp_dir=tmp / "output" / ".tmp",
    )
    cfg.gemini_api_key = "test-key"
    return cfg


def _script(lines=None, topic="একাকীত্ব", title="নীরব রাত") -> ReelScript:
    if lines is None:
        lines = [
            VerseLine(
                bengali=f"রাতের নীরবতায় লাইন {i}",
                urdu=f"رات کی خاموشی میں سطر {i}",
                style="warm storytelling",
            )
            for i in range(1, 5)
        ]
    return ReelScript(
        topic=topic,
        title=title,
        mood="gentle and reflective",
        lines=lines,
        bg_prompt="Moody night rain window, 9:16 vertical",
    )


class TestScriptPrompt(unittest.TestCase):
    def test_prompt_includes_new_options_and_craft_rules(self) -> None:
        prompt = _build_prompt(
            "একাকীত্ব",
            "Urdu",
            tone="melancholic",
            line_count=5,
            audience="students",
        )
        self.assertIn("melancholic", prompt)
        self.assertIn("exactly 5 lines", prompt)
        self.assertIn("students", prompt)
        self.assertIn("strong hook", prompt)
        self.assertIn("Craft rules", prompt)
        self.assertIn("`style`", prompt)
        self.assertIn("warm storytelling", prompt)
        self.assertIn("<short pause>", prompt)

    def test_prompt_defaults_to_six_to_eight_lines(self) -> None:
        prompt = _build_prompt("একাকীত্ব", "Urdu")
        self.assertIn("6 to 8 lines", prompt)
        self.assertIn("`style`", prompt)

    def test_prompt_none_secondary(self) -> None:
        prompt = _build_prompt("একাকীত্ব", "none")
        self.assertIn("Leave the `urdu` field as an empty string", prompt)


class TestScriptValidation(unittest.TestCase):
    def test_valid_script_has_no_issues(self) -> None:
        self.assertEqual(validate_script(_script(), "Urdu", 4), [])

    def test_detects_mixed_script(self) -> None:
        bad = _script(
            lines=[
                VerseLine(bengali="রাতের নীরবতা", urdu="آంکھوں کا آنسو"),
                VerseLine(bengali="দ্বিতীয় লাইন <sigh>", urdu="دوسری سطر"),
                VerseLine(bengali="তৃতীয় লাইন", urdu="تیسری سطر"),
                VerseLine(bengali="চতুর্থ লাইন", urdu="چوتھی سطر"),
            ]
        )
        issues = validate_script(bad, "Urdu", 4)
        self.assertTrue(any("Indic script characters" in issue for issue in issues))

    def test_detects_duplicates_and_bad_tags(self) -> None:
        bad = _script(
            lines=[
                VerseLine(bengali="একই লাইন <bogus>", urdu="ایک"),
                VerseLine(bengali="একই লাইন", urdu="دو"),
                VerseLine(bengali="তিন <sigh> <laugh>", urdu="تین"),
                VerseLine(bengali="চার", urdu="چار"),
            ]
        )
        issues = validate_script(bad, "Urdu", 4)
        joined = " ".join(issues)
        self.assertIn("unsupported speech tag", joined)
        self.assertIn("duplicates", joined)
        self.assertIn("speech tags", joined)

    def test_detects_wrong_count_and_none_secondary(self) -> None:
        script = _script()
        issues = validate_script(script, "none", 5)
        joined = " ".join(issues)
        self.assertIn("Expected exactly 5 lines", joined)
        self.assertIn("must be empty", joined)

    def test_line_count_bounds(self) -> None:
        self.assertEqual(validate_script(_script(), "Urdu", 4), [])

    def test_rejects_empty_or_invalid_style_and_mood(self) -> None:
        bad = _script(
            lines=[
                VerseLine(bengali="এক", urdu="ایک", style=""),
                VerseLine(bengali="দুই", urdu="دو", style="খুব দুঃখের"),
                VerseLine(bengali="তিন", urdu="تین", style="x" * 70),
                VerseLine(bengali="চার", urdu="چار", style="one two three four five six seven eight nine"),
            ]
        )
        bad.mood = "<sigh>"
        joined = " ".join(validate_script(bad, "Urdu", 4))
        self.assertIn("delivery style is empty", joined)
        self.assertIn("short English", joined)
        self.assertIn("keep it under 60", joined)
        self.assertIn("keep it to 8 or fewer", joined)
        self.assertIn("overall mood must not contain speech tags", joined)

    def test_tag_boundary_and_adjacent_tags_rejected(self) -> None:
        bad = _script(
            lines=[
                VerseLine(bengali="বাতা<sigh>স বলে", urdu="ایک", style="warm"),
                VerseLine(bengali="শব্দ <laugh> <breath> শেষ", urdu="دو", style="warm"),
                VerseLine(bengali="তিন", urdu="تین", style="warm"),
                VerseLine(bengali="চার", urdu="چار", style="warm"),
            ]
        )
        joined = " ".join(validate_script(bad, "Urdu", 4))
        self.assertIn("must sit at a word or punctuation boundary", joined)
        self.assertIn("adjacent", joined)


class TestScriptRepairAndCleanup(unittest.TestCase):
    def test_one_repair_retry_fixes_script(self) -> None:
        bad = _script(
            lines=[
                VerseLine(bengali="রাতের নীরবতা", urdu="آంکھوں کا آنسو"),
                VerseLine(bengali="দ্বিতীয় লাইন", urdu="دوسری سطر"),
                VerseLine(bengali="তৃতীয় লাইন", urdu="تیسری سطر"),
                VerseLine(bengali="চতুর্থ লাইন", urdu="چوتھی سطر"),
            ]
        )
        good = _script()
        calls: list[str] = []

        def fake_call(resolved, prompt, config, model):
            calls.append(prompt)
            return bad if len(calls) == 1 else good

        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            with patch("agent._call_provider", side_effect=fake_call):
                script, warnings = generate_script_checked(
                    "একাকীত্ব",
                    cfg,
                    provider="gemini",
                    line_count=4,
                    tone="melancholic",
                )
        self.assertEqual(len(calls), 2)
        self.assertIn("Indic script characters", calls[1])
        self.assertEqual(warnings, [])
        self.assertEqual(script.lines[0].urdu, good.lines[0].urdu)

    def test_cleanup_fallback_strips_bad_content_and_reports_residual(self) -> None:
        bad = _script(
            lines=[
                VerseLine(bengali="রাতের নীরবতা <bogus>", urdu="آంکھوں کا آنسو"),
                VerseLine(bengali="দ্বিতীয় লাইন", urdu="دوسری سطر"),
                VerseLine(bengali="তৃতীয় লাইন", urdu="تیسری سطر"),
                VerseLine(bengali="চতুর্থ লাইন", urdu="چوتھی سطر"),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            with patch("agent._call_provider", return_value=bad) as mocked:
                script = generate_script("একাকীত্ব", cfg, provider="gemini", line_count=5)
        self.assertEqual(mocked.call_count, 2)
        self.assertNotIn("<bogus>", script.lines[0].bengali)
        self.assertNotIn("\u0c02", script.lines[0].urdu)
        self.assertTrue(any("Expected exactly 5 lines" in i for i in validate_script(script, "Urdu", 5)))

    def test_cleanup_helper_removes_duplicates_and_empty_lines(self) -> None:
        script = _script(
            lines=[
                VerseLine(bengali="একই লাইন", urdu="ایک"),
                VerseLine(bengali="একই লাইন", urdu="دو"),
                VerseLine(bengali="<sigh>", urdu="تین"),
                VerseLine(bengali="আলাদা এক", urdu="چار"),
                VerseLine(bengali="আলাদা দুই", urdu="پانچ"),
                VerseLine(bengali="আলাদা তিন", urdu="چھ"),
            ]
        )
        cleaned = cleanup_script(script, "Urdu")
        self.assertEqual(len(cleaned.lines), 4)

    def test_cleanup_normalizes_tags_and_clears_invalid_directions(self) -> None:
        script = _script(
            lines=[
                VerseLine(bengali="বাতাস<sigh>বলে", urdu="ایک", style="warm"),
                VerseLine(bengali="শব্দ <laugh> শেষ", urdu="دو", style="খুব দুঃখের"),
                VerseLine(bengali="তিন", urdu="تین", style="x" * 70),
                VerseLine(bengali="চার", urdu="چار", style="tender and slow"),
            ]
        )
        script.mood = "<sigh>"
        cleaned = cleanup_script(script, "Urdu")
        self.assertNotIn("<sigh>", cleaned.lines[0].bengali)
        self.assertIn("<laugh>", cleaned.lines[1].bengali)
        self.assertEqual(cleaned.lines[1].style, "")
        self.assertEqual(cleaned.lines[2].style, "")
        self.assertEqual(cleaned.lines[3].style, "tender and slow")
        self.assertEqual(cleaned.mood, "")

    def test_prompt_requests_mood_and_tag_placement_rules(self) -> None:
        prompt = _build_prompt("একাকীত্ব", "Urdu")
        self.assertIn("`mood`", prompt)
        self.assertIn("work from the full script context", prompt)
        self.assertIn("Good placement", prompt)
        self.assertIn("Bad placement", prompt)
        self.assertIn("Avoid tags on the hook line", prompt)


    def test_accepts_new_tags_square_syntax_and_three_tag_budget(self) -> None:
        lines = [
            VerseLine(bengali="<whispering> শোনো...", urdu="سنو", style="hushed"),
            VerseLine(bengali="কথা <short pause> শেষ", urdu="بات", style="warm"),
            VerseLine(bengali="তিন [Giggle] বলে", urdu="تین", style="playful"),
            VerseLine(bengali="চার", urdu="چار", style="warm"),
        ]
        script = _script(lines=lines)
        self.assertEqual(validate_script(script, "Urdu", 4), [])

        too_many = _script(
            lines=lines[:3]
            + [VerseLine(bengali="চার <tsk>", urdu="چار", style="warm")]
        )
        joined = " ".join(validate_script(too_many, "Urdu", 4))
        self.assertIn("at most 3", joined)

    def test_tags_rejected_in_urdu_and_title(self) -> None:
        script = _script(
            lines=[
                VerseLine(bengali="এক", urdu="ایک <laugh>", style="warm"),
                VerseLine(bengali="দুই", urdu="دو", style="warm"),
                VerseLine(bengali="তিন", urdu="تین", style="warm"),
                VerseLine(bengali="চার", urdu="چار", style="warm"),
            ]
        )
        script.title = "নীরব <sigh> রাত"
        joined = " ".join(validate_script(script, "Urdu", 4))
        self.assertIn("Urdu translation must not contain speech tags", joined)
        self.assertIn("title must not contain speech tags", joined)

    def test_lint_warns_about_hook_and_sustained_tags(self) -> None:
        from agent import lint_script

        script = _script(
            lines=[
                VerseLine(bengali="এক <whispering>", urdu="ایک", style="warm"),
                VerseLine(bengali="দুই", urdu="دو", style="warm"),
                VerseLine(bengali="তিন", urdu="تین", style="warm"),
                VerseLine(bengali="চার", urdu="چار", style="warm"),
            ]
        )
        warnings = " ".join(lint_script(script))
        self.assertIn("hook line", warnings)
        self.assertIn("sustained delivery", warnings)

    def test_prompt_lists_new_tags_and_tag_hierarchy(self) -> None:
        prompt = _build_prompt("একাকীত্ব", "Urdu")
        for tag in ("<whispering>", "<heavy breath>", "<long pause>", "<tsk>"):
            self.assertIn(tag, prompt)
        self.assertIn("40 tags", prompt)
        self.assertIn("at most 3 tags", prompt)
        self.assertIn("point-in-time", prompt)


class TestScriptApi(unittest.TestCase):
    def test_request_schema_accepts_new_options(self) -> None:
        req = ScriptGenerateRequest(
            topic="t",
            tone="sad",
            line_count=5,
            audience="students",
        )
        self.assertEqual(req.line_count, 5)
        self.assertEqual(req.tone, "sad")
        self.assertEqual(req.audience, "students")

    def test_response_includes_warnings_and_passes_options(self) -> None:
        script = _script()
        captured: dict = {}

        def fake_checked(**kwargs):
            captured.update(kwargs)
            return script, ["Line 2: duplicate"]

        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            cfg.ensure_dirs()
            with patch("server.get_config", return_value=cfg), patch(
                "server.generate_script_checked", side_effect=fake_checked
            ):
                result = api_generate_script(
                    ScriptGenerateRequest(
                        topic="একাকীত্ব",
                        tone="melancholic",
                        line_count=4,
                        audience="students",
                    )
                )
        self.assertEqual(result["warnings"], ["Line 2: duplicate"])
        self.assertEqual(captured["tone"], "melancholic")
        self.assertEqual(captured["line_count"], 4)
        self.assertEqual(captured["audience"], "students")


if __name__ == "__main__":
    unittest.main()
