"""Unit tests for the AI Video Automation Harness pipeline."""

from __future__ import annotations

import copy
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
from caption_animations import (
    caption_animation_ids,
    compile_caption_animation_ass,
    resolve_caption_animation,
)
from config import font_line_height, get_config
from effects import BACKGROUND_EFFECT_IDS, resolve_background_effect
from main import main as cli_main
from render import background_effect_chain, build_ffmpeg_command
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
            self.assertIn("WrapStyle: 1", content)
            self.assertIn(r"\fad(300,300)", content)
            self.assertIn("Style: Secondary,", content)
            self.assertIn("Style: Bengali,", content)
            self.assertIn("রাতের নিস্তব্ধতায়", content)
            self.assertIn("رات کی خاموشی میں", content)

    def test_build_ass_subtitles_caption_controls(self) -> None:
        cfg = get_config()
        cfg.subtitle.bengali_font_size = 60
        cfg.subtitle.bengali_primary_color = "&H0000CCFF"
        cfg.subtitle.bengali_outline_color = "&H00221100"
        cfg.subtitle.bengali_outline = 3.5
        cfg.subtitle.bengali_shadow = 2.5
        cfg.subtitle.bengali_opacity = 0.5
        cfg.subtitle.bengali_x = 0.5
        cfg.subtitle.bengali_y = 0.6
        cfg.subtitle.bengali_fade_ms = 450
        cfg.subtitle.secondary_font = "Noto Naskh Arabic"
        cfg.subtitle.secondary_font_size = 46
        cfg.subtitle.secondary_opacity = 1.0
        cfg.subtitle.secondary_x = 0.3
        cfg.subtitle.secondary_y = 0.4
        cfg.subtitle.secondary_fade_ms = 250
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
            ur_size = round(46 * font_line_height(cfg.assets_dir, "Noto Naskh Arabic"))
            bn_size = round(60 * font_line_height(cfg.assets_dir, "Noto Serif Bengali"))
            self.assertIn(f"Style: Secondary,Noto Naskh Arabic,{ur_size},", content)
            self.assertIn(f"Style: Bengali,Noto Serif Bengali,{bn_size},&H0000CCFF", content)
            self.assertIn("\\fad(250,250)\\alpha&H00&\\an5\\pos(324,768)", content)
            self.assertIn("\\fad(450,450)\\alpha&H80&\\an5\\pos(540,1152)", content)
            dialogue_lines = [line for line in content.splitlines() if line.startswith("Dialogue:")]
            self.assertEqual(len(dialogue_lines), 2)
            self.assertIn(",306,306,0,,", dialogue_lines[0])
            self.assertIn("رات کی خاموشی میں", dialogue_lines[0])
            self.assertIn(",90,90,0,,", dialogue_lines[1])
            self.assertIn("রাতের নিস্তব্ধতায়", dialogue_lines[1])

            cfg.subtitle.bengali_show = False
            cfg.subtitle.secondary_show = False
            hidden_path = Path(tmp) / "hidden.ass"
            build_ass_subtitles(segments, hidden_path, cfg, show_secondary=True)
            hidden = hidden_path.read_text(encoding="utf-8")
            self.assertEqual(
                len([line for line in hidden.splitlines() if line.startswith("Dialogue:")]),
                0,
            )

    def test_caption_animations_compile_per_preset(self) -> None:
        self.assertEqual(resolve_caption_animation("does_not_exist"), "fade")
        for preset_id in caption_animation_ids():
            tags = compile_caption_animation_ass(
                preset_id=preset_id,
                intensity=0.6,
                exit_enabled=True,
                duration_ms=400,
                segment_ms=2500,
                opacity=1.0,
                x=540,
                y=960,
            )
            self.assertIn(r"\an5", tags)
            if preset_id == "none":
                self.assertEqual(tags, r"\alpha&H00&" + r"\an5\pos(540,960)")
            if preset_id == "fade":
                self.assertIn(r"\fad(400,400)", tags)
            if preset_id in {"rise", "slide_left", "slide_right"}:
                self.assertIn(r"\move(", tags)
            if preset_id in {"pop", "zoom_out"}:
                self.assertIn(r"\fscx", tags)
            if preset_id == "blur_in":
                self.assertIn(r"\blur", tags)

    def test_caption_animation_short_segment_and_exit_toggle(self) -> None:
        # 400 + 400 ms does not fit 80% of a 500 ms caption -> scaled to 200 each.
        tags = compile_caption_animation_ass(
            preset_id="rise",
            intensity=1.0,
            exit_enabled=True,
            duration_ms=400,
            segment_ms=500,
            opacity=1.0,
            x=540,
            y=960,
        )
        self.assertIn(r"\move(540,1000,540,960,0,200)", tags)
        self.assertIn(r"\t(300,500,1,\alpha&HFF&)", tags)

        no_exit = compile_caption_animation_ass(
            preset_id="rise",
            intensity=0.5,
            exit_enabled=False,
            duration_ms=400,
            segment_ms=2500,
            opacity=0.5,
            x=540,
            y=960,
        )
        # Half intensity: 40 * 0.5 = 20 px lift, base opacity 50% -> alpha 0x80.
        self.assertIn(r"\move(540,980,540,960,0,400)", no_exit)
        self.assertIn(r"\alpha&H80&", no_exit)
        self.assertNotIn("500", no_exit)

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
            self.assertIn("fontsdir='", joined)

    def test_cli_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dry.mp4"
            code = cli_main(["একাকীত্ব ও রাত", "--output", str(out), "--dry-run"])
            self.assertEqual(code, 0)

    def test_background_effect_presets_generate_distinct_motion(self) -> None:
        cfg = copy.deepcopy(get_config())
        cfg.video.bg_effect_intensity = 1.0
        chains = {
            effect: background_effect_chain(effect, cfg, 300)
            for effect in BACKGROUND_EFFECT_IDS
            if effect != "auto"
        }
        self.assertNotIn("zoompan", chains["off"])
        self.assertIn("fps=", chains["off"])
        for effect, chain in chains.items():
            if effect == "off":
                continue
            self.assertIn("zoompan", chain, effect)
            self.assertNotIn("rotate", chain, effect)
        motion_chains = {v for k, v in chains.items() if k != "off"}
        self.assertEqual(len(motion_chains), len(chains) - 1)
        self.assertIn("cos(2*PI*on/180)", chains["breathing_zoom"])
        self.assertIn("zoom+0.0008", chains["classic_ken_burns"])

        stronger = copy.deepcopy(cfg)
        stronger.video.bg_effect_intensity = 1.5
        weak = background_effect_chain("pan_left", cfg, 300)
        strong = background_effect_chain("pan_left", stronger, 300)
        self.assertNotEqual(weak, strong)
        self.assertIn("1.18", strong)

        legacy_off = copy.deepcopy(cfg)
        legacy_off.video.enable_ken_burns = False
        legacy_off.video.bg_effect = "auto"
        self.assertNotIn(
            "zoompan", background_effect_chain("auto", legacy_off, 300)
        )
        # An explicit preset still wins even on a legacy config.
        self.assertIn(
            "zoompan",
            background_effect_chain("slow_push", legacy_off, 300),
        )

    def test_auto_background_effect_is_deterministic(self) -> None:
        self.assertEqual(
            resolve_background_effect("auto", "melancholic, slow and reflective"),
            "pan_left",
        )
        self.assertEqual(resolve_background_effect("auto", "calm and peaceful"), "slow_push")
        self.assertEqual(resolve_background_effect("auto", "warm, hopeful ending"), "pull_back")
        self.assertEqual(resolve_background_effect("auto", "intense, dramatic storm"), "classic_ken_burns")
        self.assertEqual(resolve_background_effect("auto", "dreamy and mysterious"), "breathing_zoom")
        self.assertEqual(resolve_background_effect("auto", "nostalgic memory"), "pan_right")
        self.assertEqual(resolve_background_effect("auto", "epic and triumphant"), "diagonal_drift")
        self.assertEqual(resolve_background_effect("auto", ""), "slow_push")
        self.assertEqual(resolve_background_effect("auto", "unknown mood"), "slow_push")
        # Explicit choices always win over the mood map.
        self.assertEqual(resolve_background_effect("pan_right", "calm"), "pan_right")
        self.assertEqual(resolve_background_effect("bogus", "calm"), "slow_push")

    def test_ffmpeg_command_switches_preset_off(self) -> None:
        cfg = copy.deepcopy(get_config())
        cfg.video.bg_effect = "off"
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            joined = " ".join(
                build_ffmpeg_command(
                    bg_image=t / "bg.jpg",
                    voiceover_audio=t / "vo.mp3",
                    subtitle_ass=t / "subs.ass",
                    output_path=t / "out.mp4",
                    duration_sec=4.0,
                    config=cfg,
                )
            )
        self.assertNotIn("zoompan", joined)
        self.assertIn("vignette", joined)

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
            api_key="test-key",
            base_url="https://example.com/v1",
            timeout=cfg.llm_timeout_sec,
        )
        self.assertEqual(result.title, "test title")


if __name__ == "__main__":
    unittest.main()
