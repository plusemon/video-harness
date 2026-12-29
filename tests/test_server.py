"""Unit tests for the FastAPI backend helpers (no network / ffmpeg needed)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from config import AppConfig
from server import (
    LineInput,
    Settings,
    _apply_settings,
    _lines_payload,
    _resolve_asset,
    _safe_asset_name,
    _segments_from_lines,
    _verse_lines,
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


if __name__ == "__main__":
    unittest.main()
