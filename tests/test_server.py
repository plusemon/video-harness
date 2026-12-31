"""Unit tests for the FastAPI backend helpers (no network / ffmpeg needed)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from audio import elevenlabs_error_text
from config import AppConfig
from server import (
    LineInput,
    RunStateUpdateRequest,
    Settings,
    _apply_settings,
    _available_fonts,
    _lines_payload,
    _preview_cache_path,
    _resolve_asset,
    _safe_asset_name,
    _segments_from_lines,
    _verse_lines,
    api_update_run,
)


class TestServerHelpers(unittest.TestCase):
    def test_apply_settings_updates_config(self) -> None:
        cfg = AppConfig()
        s = Settings(
            voice_volume=1.25,
            bgm_volume=0.3,
            bgm_fade_out_sec=4.5,
            watermark_text="  @Studio  ",
            watermark_position="top_left",
            bengali_font="Noto Sans Bengali",
            secondary_font="Amiri",
            subtitle_fade_ms=450,
        )
        _apply_settings(cfg, s)
        self.assertAlmostEqual(cfg.audio.voice_volume, 1.25)
        self.assertAlmostEqual(cfg.audio.bgm_volume, 0.3)
        self.assertAlmostEqual(cfg.audio.bgm_fade_out_sec, 4.5)
        self.assertEqual(cfg.watermark.text, "@Studio")
        self.assertEqual(cfg.watermark.position, "top_left")
        self.assertEqual(cfg.subtitle.bengali_font, "Noto Sans Bengali")
        self.assertEqual(cfg.subtitle.secondary_font, "Amiri")
        self.assertEqual(cfg.subtitle.fade_in_ms, 450)
        self.assertEqual(cfg.subtitle.fade_out_ms, 450)

    def test_background_effect_settings_and_legacy_fallback(self) -> None:
        cfg = AppConfig()
        _apply_settings(
            cfg,
            Settings(bg_effect="breathing_zoom", bg_effect_intensity=1.25),
        )
        self.assertEqual(cfg.video.bg_effect, "breathing_zoom")
        self.assertAlmostEqual(cfg.video.bg_effect_intensity, 1.25)

        # Legacy settings without a bg_effect field keep the old Ken Burns look.
        legacy = AppConfig()
        _apply_settings(legacy, Settings(voice_volume=1.0))
        self.assertEqual(legacy.video.bg_effect, "classic_ken_burns")
        self.assertAlmostEqual(legacy.video.bg_effect_intensity, 1.0)

        legacy_off = AppConfig()
        legacy_off.video.enable_ken_burns = False
        _apply_settings(legacy_off, Settings(voice_volume=1.0))
        self.assertEqual(legacy_off.video.bg_effect, "off")

        with self.assertRaises(ValidationError):
            Settings(bg_effect="not-a-preset")
        with self.assertRaises(ValidationError):
            Settings(bg_effect_intensity=2.0)

    def test_caption_settings_map_separately(self) -> None:
        cfg = AppConfig()
        s = Settings(
            bengali_show=False,
            bengali_font="Noto Sans Bengali",
            bengali_size=64,
            bengali_color="#FFCC00",
            bengali_outline_color="#001122",
            bengali_outline_width=3.5,
            bengali_shadow=2.5,
            bengali_opacity=0.8,
            bengali_x=0.2,
            bengali_y=0.6,
            bengali_fade_ms=450,
            urdu_show=True,
            urdu_font="Noto Naskh Arabic",
            urdu_size=46,
            urdu_color="#FFFFFF",
            urdu_outline_color="#112233",
            urdu_outline_width=1.5,
            urdu_shadow=1.0,
            urdu_opacity=0.9,
            urdu_x=0.8,
            urdu_y=0.4,
            urdu_fade_ms=250,
        )
        _apply_settings(cfg, s)
        sub = cfg.subtitle
        self.assertFalse(sub.bengali_show)
        self.assertEqual(sub.bengali_font, "Noto Sans Bengali")
        self.assertEqual(sub.bengali_font_size, 64)
        self.assertEqual(sub.bengali_primary_color, "&H0000CCFF")
        self.assertEqual(sub.bengali_outline_color, "&H00221100")
        self.assertEqual(sub.bengali_outline, 3.5)
        self.assertEqual(sub.bengali_shadow, 2.5)
        self.assertAlmostEqual(sub.bengali_opacity, 0.8)
        self.assertAlmostEqual(sub.bengali_x, 0.2)
        self.assertAlmostEqual(sub.bengali_y, 0.6)
        self.assertEqual(sub.bengali_fade_ms, 450)
        self.assertTrue(sub.secondary_show)
        self.assertEqual(sub.secondary_font, "Noto Naskh Arabic")
        self.assertEqual(sub.secondary_font_size, 46)
        self.assertEqual(sub.secondary_primary_color, "&H00FFFFFF")
        self.assertEqual(sub.secondary_outline_color, "&H00332211")
        self.assertEqual(sub.secondary_outline, 1.5)
        self.assertEqual(sub.secondary_shadow, 1.0)
        self.assertAlmostEqual(sub.secondary_opacity, 0.9)
        self.assertAlmostEqual(sub.secondary_x, 0.8)
        self.assertAlmostEqual(sub.secondary_y, 0.4)
        self.assertEqual(sub.secondary_fade_ms, 250)

    def test_legacy_settings_still_apply(self) -> None:
        cfg = AppConfig()
        _apply_settings(
            cfg,
            Settings(
                secondary_font="Noto Naskh Arabic",
                subtitle_fade_ms=600,
            ),
        )
        self.assertEqual(cfg.subtitle.secondary_font, "Noto Naskh Arabic")
        self.assertEqual(cfg.subtitle.bengali_fade_ms, 600)
        self.assertEqual(cfg.subtitle.secondary_fade_ms, 600)

    def test_bundled_fonts_are_listed(self) -> None:
        cfg = AppConfig()
        fonts = _available_fonts(cfg)
        bengali = {f["name"] for f in fonts["bengali"]}
        urdu = {f["name"] for f in fonts["urdu"]}
        self.assertIn("Noto Serif Bengali", bengali)
        self.assertIn("Noto Nastaliq Urdu", urdu)
        for lang in ("bengali", "urdu"):
            for font in fonts[lang]:
                self.assertTrue((cfg.assets_dir / "fonts" / Path(font["regular_url"]).name).is_file())
                self.assertGreater(font["line_height"], 0.5)
                self.assertLess(font["line_height"], 4.0)

    def test_safe_asset_name_validation(self) -> None:
        self.assertEqual(
            _safe_asset_name("my photo (1).png", (".png",), "background"),
            "my_photo__1_.png",
        )
        with self.assertRaises(HTTPException):
            _safe_asset_name("track.wav", (".mp3",), "music")
        with self.assertRaises(HTTPException):
            _safe_asset_name("", (".png",), "background")

    def test_resolve_asset_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = AppConfig(
                assets_dir=root / "assets",
                bgm_dir=root / "assets" / "bg_music",
                overlays_dir=root / "assets" / "overlays",
                output_dir=root / "output",
                temp_dir=root / "output" / ".tmp",
            )
            bg_dir = cfg.assets_dir / "backgrounds"
            bg_dir.mkdir(parents=True)
            (bg_dir / "ok.png").write_bytes(b"png")
            (root / "secret.png").write_bytes(b"secret")

            self.assertEqual(_resolve_asset(cfg, "background", "ok.png"), (bg_dir / "ok.png").resolve())
            self.assertIsNone(_resolve_asset(cfg, "background", None))
            with self.assertRaises(HTTPException):
                _resolve_asset(cfg, "background", "../secret.png")
            with self.assertRaises(HTTPException):
                _resolve_asset(cfg, "background", "missing.png")

    def test_segments_from_lines_prefers_segments_and_fixes_order(self) -> None:
        lines = [
            LineInput(bengali="লাইন এক", urdu="سطر ایک", start=0.0, end=2.0),
            LineInput(bengali="লাইন দুই", urdu="سطر دو", start=2.0, end=4.0),
        ]
        segments = _segments_from_lines(
            [
                {"bengali": "লাইন এক", "urdu": "سطر ایک", "start": 0.2, "end": 2.4},
                {"bengali": "লাইন দুই", "urdu": "سطر دو", "start": 5.0, "end": 4.0},
            ],
            lines,
        )
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0]["start"], 0.2)
        self.assertEqual(segments[0]["end"], 2.4)
        self.assertEqual(segments[1]["end"], 5.5)

        from_lines = _segments_from_lines([], lines)
        self.assertEqual([s["start"] for s in from_lines], [0.0, 2.0])
        self.assertEqual([s["end"] for s in from_lines], [2.0, 4.0])

        with self.assertRaises(HTTPException):
            _segments_from_lines([], [])


    def test_style_and_gemini_model_flow_through(self) -> None:
        cfg = AppConfig()
        _apply_settings(
            cfg,
            Settings(
                tts_engine="gemini-tts",
                tts_model="gemini-3.8-flash-lite-tts",
                voice="Sulafat",
            ),
        )
        self.assertEqual(cfg.audio.gemini_tts_model, "gemini-3.8-flash-lite-tts")

        verses = _verse_lines(
            [LineInput(bengali="লাইন এক", urdu="سطر ایک", style="warm storytelling")]
        )
        self.assertEqual(verses[0].style, "warm storytelling")
        self.assertEqual(verses[0].bengali, "লাইন এক")

        payload = _lines_payload(
            [LineInput(bengali=" লাইন ", urdu=" سطر ", style=" warm ")]
        )
        self.assertEqual(payload[0]["style"], "warm")
        self.assertEqual(payload[0]["bengali"], "লাইন")

    def test_manual_lines_validate_tags_and_optional_style(self) -> None:
        verses = _verse_lines(
            [LineInput(bengali="বাতাস <sigh> বলে", urdu="سطر", style="")]
        )
        self.assertEqual(verses[0].style, "")
        self.assertIn("<sigh>", verses[0].bengali)

        # Square-bracket input is accepted and canonicalized to angle brackets.
        bracket = _verse_lines(
            [LineInput(bengali="বাতাস [Whispering] বলে", urdu="سطر", style="")]
        )
        self.assertIn("<whispering>", bracket[0].bengali)
        self.assertNotIn("[Whispering]", bracket[0].bengali)

        # Three tags in a script are allowed; a fourth is rejected.
        three = _verse_lines(
            [
                LineInput(bengali="এক <sigh>"),
                LineInput(bengali="দুই <laugh>"),
                LineInput(bengali="তিন <breath>"),
                LineInput(bengali="চার"),
            ]
        )
        self.assertEqual(sum(tag in three[0].bengali for tag in ("<sigh>",)), 1)

        for bad in (
            [LineInput(bengali="বাতাস <bogus> বলে")],
            [LineInput(bengali="বাতাস <laugh> <breath> বলে")],
            [LineInput(bengali="বাতা<sigh>স বলে")],
            [LineInput(bengali="এক", style="খুব দুঃখের")],
            [LineInput(bengali="এক", style="x" * 70)],
            [LineInput(bengali="এক", urdu="سطر <laugh>")],
            [
                LineInput(bengali="এক <sigh>"),
                LineInput(bengali="দুই <laugh>"),
                LineInput(bengali="তিন <breath>"),
                LineInput(bengali="চার <tsk>"),
            ],
        ):
            with self.assertRaises(HTTPException) as ctx:
                _verse_lines(bad)
            self.assertEqual(ctx.exception.status_code, 400)

    def test_elevenlabs_model_flows_and_defaults_to_bengali_capable_v3(self) -> None:
        cfg = AppConfig()
        self.assertEqual(cfg.audio.elevenlabs_model_id, "eleven_v3")
        _apply_settings(cfg, Settings(elevenlabs_model="eleven_multilingual_v2"))
        self.assertEqual(cfg.audio.elevenlabs_model_id, "eleven_multilingual_v2")

    def test_elevenlabs_library_error_has_free_plan_message(self) -> None:
        message = elevenlabs_error_text(
            403, "Voice Library voices are not available on the free plan"
        )
        self.assertIn("Voice Library", message)
        self.assertIn("free plan", message)
        self.assertIn("custom voice ID", message)
        self.assertNotIn("free plan", elevenlabs_error_text(401, "invalid api key"))

    def test_update_run_persists_settings_assets_and_script_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(
                assets_dir=Path(tmp) / "assets",
                bgm_dir=Path(tmp) / "assets" / "bg_music",
                overlays_dir=Path(tmp) / "assets" / "overlays",
                output_dir=Path(tmp) / "output",
                temp_dir=Path(tmp) / "output" / ".tmp",
            )
            run_dir = cfg.output_dir / "demo_run"
            run_dir.mkdir(parents=True)
            (run_dir / "run.json").write_text(
                '{"run_id": "demo_run", "topic": "Old", "created_at": "x"}',
                encoding="utf-8",
            )
            (run_dir / "script.json").write_text(
                '{"topic": "Old", "title": "Old", "mood": "", "lines": []}',
                encoding="utf-8",
            )
            payload = RunStateUpdateRequest(
                topic="New topic",
                title="New title",
                mood="sad",
                lines=[LineInput(bengali="লাইন", urdu="سطر", start=0.0, end=1.5)],
                settings=Settings(bgm_volume=0.4, bengali_size=72),
                assets={"background": "bg.png", "music": "song.mp3", "overlay": None},
                script_options={"tone": "tragic", "line_count": 8, "audience": "all"},
            )
            with patch("server.get_config", return_value=cfg):
                result = api_update_run("demo_run", payload)
                with self.assertRaises(HTTPException):
                    api_update_run(
                        "demo_run",
                        RunStateUpdateRequest(assets={"music": "../escape.mp3"}),
                    )
            self.assertEqual(result["run"]["title"], "New title")
            self.assertEqual(result["run"]["assets"]["music"], "song.mp3")
            self.assertEqual(result["run"]["assets"]["background"], "bg.png")
            saved = __import__("json").loads(
                (run_dir / "run.json").read_text(encoding="utf-8")
            )
            self.assertEqual(saved["topic"], "New topic")
            self.assertEqual(saved["mood"], "sad")
            self.assertAlmostEqual(saved["settings"]["bgm_volume"], 0.4)
            self.assertEqual(saved["lines"][0]["bengali"], "লাইন")
            self.assertEqual(saved["script_options"]["line_count"], 8)
            script = __import__("json").loads(
                (run_dir / "script.json").read_text(encoding="utf-8")
            )
            self.assertEqual(script["title"], "New title")
            self.assertEqual(script["mood"], "sad")

    def test_preview_cache_path_is_stable_and_scoped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(
                assets_dir=Path(tmp) / "assets",
                bgm_dir=Path(tmp) / "assets" / "bg_music",
                overlays_dir=Path(tmp) / "assets" / "overlays",
                output_dir=Path(tmp) / "output",
                temp_dir=Path(tmp) / "output" / ".tmp",
            )
            first = _preview_cache_path(cfg, "gemini", "Sulafat", "gemini-3.8-flash-lite-tts")
            again = _preview_cache_path(cfg, "gemini", "Sulafat", "gemini-3.8-flash-lite-tts")
            other = _preview_cache_path(cfg, "gemini", "Kore", "gemini-3.8-flash-lite-tts")
            self.assertEqual(first, again)
            self.assertNotEqual(first, other)
            self.assertTrue(first.is_relative_to(cfg.output_dir))


if __name__ == "__main__":
    unittest.main()
