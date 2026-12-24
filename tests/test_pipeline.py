"""Unit tests for the AI Video Automation Harness pipeline."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from agent import ReelScript, VerseLine, _call_openai
from config import get_config
from main import main as cli_main
from render import build_ffmpeg_command
from subtitle import build_ass_subtitles, format_ass_time


class TestPipeline(unittest.TestCase):
    def test_config_defaults(self) -> None:
        cfg = get_config()
        self.assertEqual(cfg.video.width, 1080)
        self.assertEqual(cfg.video.height, 1920)
        self.assertAlmostEqual(cfg.audio.voice_volume, 1.0)
        self.assertAlmostEqual(cfg.audio.bgm_volume, 0.15)
        self.assertEqual(cfg.subtitle.fade_in_ms, 300)
        self.assertEqual(cfg.subtitle.fade_out_ms, 300)

    def test_reel_script_validation(self) -> None:
        lines = [
            VerseLine(bengali=f"লাইন {i}", urdu=f"سطر {i}")
            for i in range(6)
        ]
        script = ReelScript(
            topic="একাকীত্ব",
            title="নীরব রাত",
            lines=lines,
            bg_prompt="Moody night rain window, 9:16 vertical",
        )
        self.assertEqual(len(script.lines), 6)

    def test_format_ass_time(self) -> None:
        self.assertEqual(format_ass_time(0.0), "0:00:00.00")
        self.assertEqual(format_ass_time(65.43), "0:01:05.43")
        self.assertEqual(format_ass_time(3661.999), "1:01:02.00")

    def test_build_ass_subtitles(self) -> None:
        cfg = get_config()
        segments = [
            {
                "index": 0,
                "bengali": "রাতের নিস্তব্ধতায়",
                "urdu": "رات کی خاموشی میں",
                "start": 0.0,
                "end": 2.5,
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ass_path = Path(tmp) / "test.ass"
            build_ass_subtitles(segments, ass_path, cfg, show_secondary=True)
            content = ass_path.read_text(encoding="utf-8")
            self.assertIn("PlayResX: 1080", content)
            self.assertIn("PlayResY: 1920", content)
            self.assertIn(r"\fad(300,300)", content)
            self.assertIn("Style: Secondary,", content)
            self.assertIn("Style: Bengali,", content)
            self.assertIn("রাতের নিস্তব্ধতায়", content)
            self.assertIn("رات کی خاموشی میں", content)

    def test_build_ffmpeg_command_layers(self) -> None:
        cfg = get_config()
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            bg = t / "bg.jpg"
            vo = t / "vo.mp3"
            bgm = t / "bgm.mp3"
            ov = t / "dust.mp4"
            ass = t / "subs.ass"
            out = t / "out.mp4"
            cmd = build_ffmpeg_command(
                bg_image=bg,
                voiceover_audio=vo,
                subtitle_ass=ass,
                output_path=out,
                duration_sec=18.0,
                config=cfg,
                bg_audio=bgm,
                overlay_video=ov,
                brand_name="@TestBrand",
            )
            joined = " ".join(cmd)
            self.assertIn("zoompan", joined)
            self.assertIn("vignette", joined)
            self.assertIn("blend=all_mode='screen'", joined)
            self.assertIn("volume=0.15", joined)
            self.assertIn("afade=t=out", joined)
            self.assertIn("drawtext=text='@TestBrand'", joined)
            self.assertIn("ass='", joined)

    def test_cli_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dry.mp4"
            code = cli_main(["একাকীত্ব ও রাত", "--output", str(out), "--dry-run"])
            self.assertEqual(code, 0)

    def test_openai_compatible_base_url_from_env(self) -> None:
        with patch.dict(os.environ, {"OPENAI_BASE_URL": "https://example.com/v1"}):
            cfg = get_config()
            self.assertEqual(cfg.openai_base_url, "https://example.com/v1")

    def test_call_openai_passes_base_url_and_api_key(self) -> None:
        cfg = get_config()
        cfg.openai_api_key = "test-key"
        cfg.openai_base_url = "https://example.com/v1"
        cfg.openai_model = "custom-model"

        sample_script = ReelScript(
            topic="test",
            title="test title",
            lines=[VerseLine(bengali=f"লাইন {i}", urdu=f"سطر {i}") for i in range(6)],
            bg_prompt="minimalist rain night",
        )
        fake_response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(parsed=sample_script, content=None)
                )
            ]
        )
        mock_client = MagicMock()
        mock_client.beta.chat.completions.parse.return_value = fake_response
        mock_openai_cls = MagicMock(return_value=mock_client)
        fake_openai_mod = SimpleNamespace(OpenAI=mock_openai_cls)

        with patch.dict(sys.modules, {"openai": fake_openai_mod}):
            result = _call_openai("prompt", cfg)

        mock_openai_cls.assert_called_once_with(
            api_key="test-key", base_url="https://example.com/v1"
        )
        self.assertEqual(result.title, "test title")


if __name__ == "__main__":
    unittest.main()
