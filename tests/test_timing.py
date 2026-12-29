"""Tests for line-timing logic: silence splitting, word mapping, normalization."""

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

import audio
from agent import VerseLine
from audio import (
    _align_with_silence,
    _align_with_stable_ts,
    _detect_silences,
    _normalize_segments,
    _spans_from_words,
    _split_by_silences,
    extract_timestamps,
)
from config import AppConfig


def _lines(count: int) -> list[VerseLine]:
    words = ["এক দুই", "তিন চার", "পাঁচ ছয়", "সাত আট", "নয় দশ", "এগারো বারো"]
    return [VerseLine(bengali=words[i % len(words)], urdu="") for i in range(count)]


class TestSilenceSplitting(unittest.TestCase):
    def test_detect_silences_parses_ffmpeg_output(self) -> None:
        stderr = "\n".join(
            [
                "[silencedetect @ 0x1] silence_start: 1.421333",
                "[silencedetect @ 0x1] silence_end: 1.800792 | silence_duration: 0.379458",
                "[silencedetect @ 0x1] silence_start: 3.25",
                "[silencedetect @ 0x1] silence_end: 4.5 | silence_duration: 1.25",
            ]
        )
        fake = SimpleNamespace(stderr=stderr, returncode=0)
        with patch.object(audio.subprocess, "run", return_value=fake):
            silences = _detect_silences(Path("x.mp3"))
        self.assertEqual(silences, [(1.421333, 1.800792), (3.25, 4.5)])

    def test_split_by_silences_exact_line_count(self) -> None:
        spans = _split_by_silences([(1.0, 1.5), (3.0, 3.5)], total_duration=5.0, line_count=3)
        self.assertEqual(spans, [(0.0, 1.0), (1.5, 3.0), (3.5, 5.0)])

    def test_split_by_silences_keeps_longest_pauses_as_dividers(self) -> None:
        silences = [(1.0, 1.2), (2.0, 2.9), (5.0, 5.4), (7.0, 8.0)]
        spans = _split_by_silences(silences, total_duration=10.0, line_count=3)
        self.assertEqual(spans, [(0.0, 2.0), (2.9, 7.0), (8.0, 10.0)])

    def test_split_by_silences_returns_none_when_too_few_pauses(self) -> None:
        self.assertIsNone(
            _split_by_silences([(2.0, 2.5)], total_duration=10.0, line_count=4)
        )
        self.assertIsNone(_split_by_silences([], total_duration=0.0, line_count=2))

    def test_align_with_silence_builds_non_overlapping_segments(self) -> None:
        lines = _lines(3)
        segments = _align_with_silence(
            lines, [(1.0, 1.5), (3.0, 3.5)], total_duration=5.0
        )
        self.assertIsNotNone(segments)
        self.assertEqual([(s["start"], s["end"]) for s in segments], [
            (0.0, 1.0),
            (1.5, 3.0),
            (3.5, 5.0),
        ])


class TestWordMapping(unittest.TestCase):
    def test_spans_from_words_groups_words_per_line(self) -> None:
        lines = _lines(3)
        words = [
            ("এক", 0.1, 0.3),
            ("দুই", 0.4, 0.8),
            ("তিন", 1.0, 1.4),
            ("চার", 1.5, 1.9),
            ("পাঁচ", 2.0, 2.3),
            ("ছয়", 2.4, 2.8),
        ]
        spans = _spans_from_words(lines, words)
        self.assertEqual(spans, [(0.1, 0.8), (1.0, 1.9), (2.0, 2.8)])

    def test_spans_from_words_none_on_mismatch(self) -> None:
        lines = _lines(2)
        self.assertIsNone(_spans_from_words(lines, [("এক", 0.1, 0.2)]))
        self.assertIsNone(
            _spans_from_words(
                [VerseLine(bengali="<sigh>")], [("এক", 0.1, 0.2)]
            )
        )

    def test_stable_ts_falls_back_to_word_mapping(self) -> None:
        lines = _lines(3)
        words = [
            SimpleNamespace(word="এক", start=0.1, end=0.3),
            SimpleNamespace(word="দুই", start=0.4, end=0.8),
            SimpleNamespace(word="তিন", start=1.0, end=1.4),
            SimpleNamespace(word="চার", start=1.5, end=1.9),
            SimpleNamespace(word="পাঁচ", start=2.0, end=2.3),
            SimpleNamespace(word="ছয়", start=2.4, end=2.8),
        ]
        result = SimpleNamespace(
            segments=[SimpleNamespace(start=0.1, end=2.8, words=words)]
        )
        model = SimpleNamespace(align=lambda *args, **kwargs: result)
        fake_stable = SimpleNamespace(load_model=lambda name: model)
        with patch.dict(sys.modules, {"stable_whisper": fake_stable}):
            segments = _align_with_stable_ts(Path("x.mp3"), lines, "base")
        self.assertEqual(
            [(s["start"], s["end"]) for s in segments],
            [(0.1, 0.8), (1.0, 1.9), (2.0, 2.8)],
        )

    def test_stable_ts_returns_none_when_words_do_not_match(self) -> None:
        lines = _lines(3)
        result = SimpleNamespace(
            segments=[
                SimpleNamespace(
                    start=0.0,
                    end=1.0,
                    words=[SimpleNamespace(word="এক", start=0.0, end=0.5)],
                )
            ]
        )
        model = SimpleNamespace(align=lambda *args, **kwargs: result)
        fake_stable = SimpleNamespace(load_model=lambda name: model)
        with patch.dict(sys.modules, {"stable_whisper": fake_stable}):
            self.assertIsNone(_align_with_stable_ts(Path("x.mp3"), lines, "base"))


class TestNormalizationAndFallback(unittest.TestCase):
    def test_normalize_segments_never_overlap(self) -> None:
        segments = [
            {"index": 0, "start": 0.0, "end": 2.0},
            {"index": 1, "start": 1.5, "end": 3.0},
            {"index": 2, "start": 2.8, "end": 2.9},
            {"index": 3, "start": 3.5, "end": 99.0},
        ]
        normalized = _normalize_segments(segments, total_duration=5.0)
        self.assertEqual([s["index"] for s in normalized], [0, 1, 2, 3])
        for prev, curr in zip(normalized, normalized[1:]):
            self.assertLessEqual(prev["end"], curr["start"])
            self.assertGreater(curr["end"], curr["start"])
        self.assertGreaterEqual(normalized[0]["start"], 0.0)
        self.assertLessEqual(normalized[-1]["end"], 5.0)

    def test_normalize_segments_handles_zero_duration(self) -> None:
        normalized = _normalize_segments(
            [{"index": 0, "start": 1.0, "end": 1.0}], total_duration=0.0
        )
        self.assertGreater(normalized[0]["end"], normalized[0]["start"])

    def test_silencedetect_backend_produces_stripped_segments(self) -> None:
        lines = [
            VerseLine(bengali="এক <sigh> দুই", urdu="ایک"),
            VerseLine(bengali="তিন চার", urdu="دو"),
        ]
        cfg = AppConfig()
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.object(audio, "get_audio_duration", return_value=6.0),
                patch.object(
                    audio,
                    "_align_with_stable_ts",
                    side_effect=ImportError("no stable_whisper"),
                ),
                patch.object(
                    audio,
                    "_align_with_whisper",
                    side_effect=ImportError("no whisper"),
                ),
                patch.object(
                    audio,
                    "_detect_silences",
                    return_value=[(2.5, 3.0)],
                ),
            ):
                segments = extract_timestamps(
                    Path(tmp) / "voice.mp3", lines, cfg, backend="auto"
                )
        self.assertEqual(
            [(s["start"], s["end"]) for s in segments], [(0.0, 2.5), (3.0, 6.0)]
        )
        self.assertEqual(segments[0]["bengali"], "এক দুই")

    def test_proportional_fallback_logs_and_reports_warning(self) -> None:
        lines = _lines(3)
        cfg = AppConfig()
        warnings: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.object(audio, "get_audio_duration", return_value=6.0),
                patch.object(audio, "_detect_silences", return_value=[]),
                self.assertLogs("audio", level="WARNING") as logs,
            ):
                segments = extract_timestamps(
                    Path(tmp) / "voice.mp3",
                    lines,
                    cfg,
                    backend="silencedetect",
                    warnings=warnings,
                )
        self.assertEqual(len(segments), 3)
        self.assertEqual(len(warnings), 1)
        self.assertIn("proportional", warnings[0])
        self.assertTrue(any("proportional" in line for line in logs.output))
        for prev, curr in zip(segments, segments[1:]):
            self.assertLessEqual(prev["end"], curr["start"])

    def test_explicit_proportional_does_not_warn(self) -> None:
        lines = _lines(2)
        cfg = AppConfig()
        warnings: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(audio, "get_audio_duration", return_value=4.0):
                extract_timestamps(
                    Path(tmp) / "voice.mp3",
                    lines,
                    cfg,
                    backend="proportional",
                    warnings=warnings,
                )
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
