"""Tests for Gemini TTS integration: request shape, caching, quota, tag stripping."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from agent import ReelScript, VerseLine, _build_prompt
from audio import (
    _bump_quota,
    _gemini_cache_path,
    _gemini_tts_synthesize,
    _script_audio_items,
    extract_timestamps,
    quota_snapshot,
    strip_speech_tags,
    synthesize_voiceover,
)
from config import AppConfig
from subtitle import build_ass_subtitles


def _make_config(tmp: Path) -> AppConfig:
    cfg = AppConfig(
        assets_dir=tmp / "assets",
        bgm_dir=tmp / "assets" / "bg_music",
        overlays_dir=tmp / "assets" / "overlays",
        output_dir=tmp / "output",
        temp_dir=tmp / "output" / ".tmp",
    )
    cfg.gemini_api_key = "test-key"
    cfg.audio.gemini_tts_model = "gemini-3.8-flash-tts"
    cfg.audio.gemini_tts_voice = "Sulafat"
    cfg.audio.gemini_tts_daily_limit = 10
    return cfg


class _FakeAPIError(Exception):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


def _fake_genai(audio_bytes: bytes, calls: list, error: Exception | None = None):
    def generate_content(**kwargs):
        calls.append(kwargs)
        if error is not None:
            raise error
        return SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(
                        parts=[
                            SimpleNamespace(
                                inline_data=SimpleNamespace(
                                    data=audio_bytes, mime_type="audio/wav"
                                )
                            )
                        ]
                    )
                )
            ]
        )

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    return SimpleNamespace(Client=lambda **kwargs: client)


class TestGeminiTTS(unittest.TestCase):
    def test_style_defaults_empty_and_old_scripts_still_load(self) -> None:
        old_payload = {
            "topic": "একাকীত্ব",
            "title": "নীরব রাত",
            "lines": [
                {"bengali": f"লাইন {i}", "urdu": f"سطر {i}"} for i in range(6)
            ],
            "bg_prompt": "Moody night, 9:16 vertical",
        }
        script = ReelScript.model_validate_json(json.dumps(old_payload))
        self.assertEqual(script.lines[0].style, "")
        self.assertEqual(script.mood, "")
        self.assertEqual(VerseLine(bengali="ক").style, "")

    def test_script_prompt_requests_style_per_line(self) -> None:
        prompt = _build_prompt("একাকীত্ব", "Urdu")
        self.assertIn("`style`", prompt)
        self.assertIn("warm storytelling", prompt)
        self.assertIn("<short pause>", prompt)

    def test_strip_speech_tags(self) -> None:
        text = "বাতাস <sigh> বলে,<short pause> শুনি <laugh> কেউ?"
        self.assertEqual(strip_speech_tags(text), "বাতাস বলে, শুনি কেউ?")

    def test_one_request_with_one_styled_part_per_line(self) -> None:
        lines = [
            VerseLine(bengali="এক", style="warm, slow storytelling"),
            VerseLine(bengali="দুই"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            out = Path(tmp) / "voice.wav"
            calls: list = []
            with patch.dict(
                sys.modules, {"google.genai": _fake_genai(b"RIFF-audio", calls)}
            ):
                _gemini_tts_synthesize(lines, out, cfg)

            self.assertEqual(out.read_bytes(), b"RIFF-audio")
            self.assertEqual(len(calls), 1)
            request = calls[0]
            parts = request["contents"][0]["parts"]
            self.assertEqual(len(parts), 2)
            self.assertEqual(parts[0]["text"], "এক")
            self.assertEqual(
                parts[0]["speech_metadata"], {"style": "warm, slow storytelling"}
            )
            self.assertNotIn("speech_metadata", parts[1])
            self.assertEqual(
                request["config"]["speech_config"]["voice_config"]["voice"], "Sulafat"
            )
            self.assertEqual(request["config"]["response_modalities"], ["AUDIO"])
            self.assertEqual(request["model"], "gemini-3.8-flash-tts")
            self.assertEqual(quota_snapshot(cfg)["models"]["gemini-3.8-flash-tts"]["used"], 1)

    def test_cache_hit_uses_no_request_or_quota(self) -> None:
        lines = [VerseLine(bengali="এক", style="warm")]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            out = Path(tmp) / "voice.wav"
            calls: list = []
            cache = _gemini_cache_path(
                cfg, cfg.audio.gemini_tts_model, "Sulafat", lines, ".wav"
            )
            with patch.dict(
                sys.modules, {"google.genai": _fake_genai(b"RIFF-first", calls)}
            ):
                _gemini_tts_synthesize(lines, out, cfg)
                self.assertTrue(cache.is_file())
                first_count = quota_snapshot(cfg)["models"]["gemini-3.8-flash-tts"]["used"]
                cached_copy = Path(tmp) / "again.wav"
                _gemini_tts_synthesize(lines, cached_copy, cfg)

            self.assertEqual(len(calls), 1)
            self.assertEqual(cached_copy.read_bytes(), Path(out).read_bytes())
            self.assertEqual(
                quota_snapshot(cfg)["models"]["gemini-3.8-flash-tts"]["used"], first_count
            )

    def test_429_raises_clear_error_without_retry_or_switch(self) -> None:
        lines = [VerseLine(bengali="এক", style="warm")]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            out = Path(tmp) / "voice.wav"
            calls: list = []
            error = _FakeAPIError("429 RESOURCE_EXHAUSTED: quota", code=429)
            with patch.dict(
                sys.modules, {"google.genai": _fake_genai(b"", calls, error=error)}
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    _gemini_tts_synthesize(lines, out, cfg)

            message = str(ctx.exception)
            self.assertIn("quota", message.lower())
            self.assertIn("gemini-3.8-flash-tts", message)
            self.assertIn("Draft", message)
            self.assertEqual(len(calls), 1)
            self.assertEqual(
                quota_snapshot(cfg)["models"]["gemini-3.8-flash-tts"]["used"], 0
            )

    def test_quota_resets_on_pacific_date_rollover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            cfg.output_dir.mkdir(parents=True, exist_ok=True)
            model = cfg.audio.gemini_tts_model
            (cfg.output_dir / ".quota.json").write_text(
                json.dumps({"date": "1999-01-01", "counts": {model: 9}}),
                encoding="utf-8",
            )
            snapshot = quota_snapshot(cfg)
            self.assertEqual(snapshot["models"][model]["used"], 0)
            self.assertEqual(snapshot["models"][model]["remaining"], 10)
            self.assertIn("reset_at", snapshot)

            _bump_quota(cfg, model)
            _bump_quota(cfg, "gemini-3.8-flash-lite-tts")
            snapshot = quota_snapshot(cfg)
            self.assertEqual(snapshot["models"][model]["used"], 1)
            self.assertEqual(
                snapshot["models"]["gemini-3.8-flash-lite-tts"]["used"], 1
            )
            self.assertEqual(snapshot["limit"], 10)

    def test_tags_never_reach_subtitles(self) -> None:
        lines = [
            VerseLine(bengali="প্রথম <sigh> লাইন", urdu="پہلی سطر"),
            VerseLine(bengali="দ্বিতীয় <short pause> লাইন", style="warm"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            segments = extract_timestamps(
                audio_path=Path(tmp) / "missing.wav",
                lines=lines,
                config=cfg,
                backend="proportional",
            )

            joined = " ".join(seg["bengali"] for seg in segments)
            self.assertNotIn("<", joined)
            self.assertNotIn(">", joined)
            self.assertEqual(len(segments), 2)

            ass_path = Path(tmp) / "subs.ass"
            build_ass_subtitles(
                segments=[
                    {
                        "bengali": "ক <laugh> খ",
                        "urdu": "الف <sigh> ب",
                        "start": 0,
                        "end": 1,
                    }
                ],
                output_path=ass_path,
                config=cfg,
                show_secondary=True,
            )
            content = ass_path.read_text(encoding="utf-8")
        self.assertNotIn("<laugh>", content)
        self.assertNotIn("<sigh>", content)

    def test_strip_handles_square_tags_and_keeps_unknown_square_text(self) -> None:
        self.assertEqual(
            strip_speech_tags("এক [sigh] দুই [unknown] <heavy breath> তিন"),
            "এক দুই [unknown] তিন",
        )

    def test_gemini_receives_canonical_angle_tags(self) -> None:
        lines = [VerseLine(bengali="এক [Sigh] দুই <heavy-breath>", style="warm")]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            out = Path(tmp) / "voice.wav"
            calls: list = []
            with patch.dict(
                sys.modules, {"google.genai": _fake_genai(b"RIFF-audio", calls)}
            ):
                _gemini_tts_synthesize(lines, out, cfg)
            parts = calls[0]["contents"][0]["parts"]
            self.assertEqual(parts[0]["text"], "এক <sigh> দুই <heavy breath>")

    def test_cache_key_normalizes_bracket_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            angle = _gemini_cache_path(
                cfg, "m", "v", [VerseLine(bengali="এক <sigh> দুই")], ".mp3"
            )
            bracket = _gemini_cache_path(
                cfg, "m", "v", [VerseLine(bengali="এক [Sigh] দুই")], ".mp3"
            )
            self.assertEqual(angle, bracket)

    def test_script_audio_items_split_pause_tags(self) -> None:
        items = _script_audio_items(
            [
                VerseLine(bengali="এক <short pause> দুই <laugh> তিন"),
                VerseLine(bengali="চার <long pause> পাঁচ"),
            ]
        )
        self.assertEqual(
            [item["kind"] for item in items],
            ["speech", "pause", "speech", "pause", "speech"],
        )
        self.assertEqual(items[0]["text"], "এক")
        self.assertEqual(items[1]["seconds"], 0.25)
        self.assertEqual(items[2]["text"], "দুই তিন চার")
        self.assertEqual(items[3]["seconds"], 0.7)
        self.assertEqual(items[4]["text"], "পাঁচ")

    def test_non_gemini_renders_pauses_and_shifts_boundaries(self) -> None:
        lines = [VerseLine(bengali="এক <short pause> দুই", style="warm")]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(Path(tmp))
            out = Path(tmp) / "voice.mp3"
            calls: list[dict] = []
            parts_seen: list[list[tuple[str, object]]] = []

            async def fake_edge(text, output_path, voice, rate):
                calls.append({"text": text})
                Path(output_path).write_bytes(b"fake-mp3")
                return [
                    {
                        "type": "SentenceBoundary",
                        "text": text,
                        "start": 0.0,
                        "end": 0.5,
                    }
                ]

            def fake_concat(parts, output_path):
                parts_seen.append(list(parts))
                Path(output_path).write_bytes(b"final")

            with patch("audio._edge_tts_synthesize_async", side_effect=fake_edge), patch(
                "audio.get_audio_duration", return_value=1.0
            ), patch("audio._concat_audio_parts", side_effect=fake_concat):
                _, boundaries = synthesize_voiceover(
                    lines, out, cfg, engine="edge-tts", voice="bn-BD-Test"
                )

            self.assertEqual(calls, [{"text": "এক"}, {"text": "দুই"}])
            kinds = [kind for kind, _ in parts_seen[0]]
            self.assertEqual(kinds, ["audio", "silence", "audio"])
            self.assertAlmostEqual(boundaries[0]["start"], 0.0)
            self.assertAlmostEqual(boundaries[1]["start"], 1.25)
            self.assertEqual(out.read_bytes(), b"final")


if __name__ == "__main__":
    unittest.main()
