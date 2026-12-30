"""Procedural dust/particle overlay clip generator.

Renders a seamless looping overlay video on demand and caches it on disk.
The clip has a black background so ``render.py`` can composite it with the
``screen`` blend mode, where black is effectively transparent.
"""

from __future__ import annotations

import hashlib
import math
import random
import struct
import subprocess
import zlib
from dataclasses import dataclass
from pathlib import Path

OVERLAY_DIRECTIONS = (
    "up",
    "down",
    "left",
    "right",
    "diagonal_up",
    "diagonal_down",
)

# Reference clip resolution (9:16). The renderer upscales it to the output size;
# keeping it modest makes on-demand generation fast while soft particles scale
# cleanly.
REF_W, REF_H = 360, 640
FPS = 30
DURATION = 6.0
FRAMES = int(FPS * DURATION)

COLORS = ((255, 226, 170), (255, 238, 205), (255, 210, 140), (255, 248, 230))


@dataclass(frozen=True)
class ParticleParams:
    count: int = 110
    speed: float = 1.0
    direction: str = "up"
    size: float = 1.0
    twinkle: float = 1.0


def normalize_params(
    count: int = 110,
    speed: float = 1.0,
    direction: str = "up",
    size: float = 1.0,
    twinkle: float = 1.0,
) -> ParticleParams:
    direction = direction if direction in OVERLAY_DIRECTIONS else "up"
    return ParticleParams(
        count=max(1, min(300, int(round(count)))),
        speed=max(0.25, min(3.0, float(speed))),
        direction=direction,
        size=max(0.5, min(2.5, float(size))),
        twinkle=max(0.0, min(3.0, float(twinkle))),
    )


def _params_hash(params: ParticleParams) -> str:
    key = (
        f"{params.count}|{params.speed:.3f}|{params.direction}|"
        f"{params.size:.3f}|{params.twinkle:.3f}|{REF_W}x{REF_H}|{FPS}|{DURATION}"
    )
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def _build_particles(params: ParticleParams) -> list[dict]:
    rng = random.Random(7)
    base_screens = max(1, int(round(params.speed * 2)))
    scale = (REF_W / 1080.0) * params.size
    big_count = max(1, int(round(params.count * 0.1))) if params.count >= 4 else 0
    small_count = params.count - big_count
    particles: list[dict] = []
    for i in range(params.count):
        big = i >= small_count
        if big:
            r = rng.uniform(14.0, 34.0) * scale
            alpha = rng.uniform(0.12, 0.30)
        else:
            r = rng.uniform(2.5, 8.5) * scale
            alpha = rng.uniform(0.30, 0.90)
        # Whole screens per loop keeps the motion seamless across the loop
        # boundary; the per-particle integer adds natural speed variation.
        screens = max(1, int(round(base_screens * rng.uniform(0.7, 1.4))))
        d = params.direction
        if d == "up":
            vx, vy = 0.0, -REF_H * screens
            sway = rng.uniform(0.01, 0.035) * REF_W
            sway_axis = "x"
        elif d == "down":
            vx, vy = 0.0, REF_H * screens
            sway = rng.uniform(0.01, 0.035) * REF_W
            sway_axis = "x"
        elif d == "left":
            vx, vy = -REF_W * screens, 0.0
            sway = rng.uniform(0.01, 0.035) * REF_H
            sway_axis = "y"
        elif d == "right":
            vx, vy = REF_W * screens, 0.0
            sway = rng.uniform(0.01, 0.035) * REF_H
            sway_axis = "y"
        elif d == "diagonal_up":
            vx, vy = REF_W * screens, -REF_H * screens
            sway = rng.uniform(0.005, 0.02) * REF_W
            sway_axis = "x"
        else:  # diagonal_down
            vx, vy = REF_W * screens, REF_H * screens
            sway = rng.uniform(0.005, 0.02) * REF_W
            sway_axis = "x"
        twinkle_active = params.twinkle > 0.001
        twinkle_cycles = (
            max(1, int(round(rng.randint(1, 3) * params.twinkle)))
            if twinkle_active
            else 0
        )
        particles.append(
            {
                "x": rng.random() * REF_W,
                "y": rng.random() * REF_H,
                "vx": vx,
                "vy": vy,
                "sway": sway,
                "sway_axis": sway_axis,
                "sway_cycles": rng.randint(1, 2),
                "sway_phase": rng.random() * math.tau,
                "r": r,
                "a": alpha,
                "tw_cycles": twinkle_cycles,
                "tw_amp": min(1.0, params.twinkle),
                "tw_phase": rng.random() * math.tau,
                "color": COLORS[i % len(COLORS)],
            }
        )
    return particles


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def _encode_png(width: int, height: int, rgb: bytearray) -> bytes:
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 1))
        + _png_chunk(b"IEND", b"")
    )


def render_overlay_clip(params: ParticleParams, output_path: Path) -> Path:
    """Render the parametric particle clip to ``output_path`` (H.264 MP4)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    particles = _build_particles(params)
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdin is not None
    W, H = REF_W, REF_H
    for f in range(FRAMES):
        t = f / FRAMES  # 0..1 around the loop
        buf = bytearray(W * H * 3)
        for p in particles:
            cx = (p["x"] + p["vx"] * t) % W
            cy = (p["y"] + p["vy"] * t) % H
            sway = p["sway"] * math.sin(
                math.tau * p["sway_cycles"] * t + p["sway_phase"]
            )
            if p["sway_axis"] == "x":
                cx = (cx + sway) % W
            else:
                cy = (cy + sway) % H
            twinkle = 1.0
            if p["tw_cycles"]:
                twinkle = 1.0 - p["tw_amp"] * 0.45 * (
                    0.5
                    + 0.5
                    * math.sin(math.tau * p["tw_cycles"] * t + p["tw_phase"])
                )
            base = p["a"] * twinkle
            if base <= 0.01:
                continue
            r = p["r"]
            rad = int(math.ceil(r * 2.2))
            col = p["color"]
            x0, x1 = int(cx) - rad, int(cx) + rad + 1
            y0, y1 = int(cy) - rad, int(cy) + rad + 1
            inv_r2 = 1.0 / (r * r)
            for yy in range(y0, y1):
                dy = yy - cy
                wy = yy % H
                row = wy * W * 3
                dy2 = dy * dy
                for xx in range(x0, x1):
                    dx = xx - cx
                    d2 = (dx * dx + dy2) * inv_r2
                    if d2 > 4.5:
                        continue
                    g = math.exp(-d2 * 1.4) * base
                    if g < 0.004:
                        continue
                    idx = row + (xx % W) * 3
                    v0 = buf[idx] + col[0] * g
                    v1 = buf[idx + 1] + col[1] * g
                    v2 = buf[idx + 2] + col[2] * g
                    buf[idx] = 255 if v0 > 255 else int(v0)
                    buf[idx + 1] = 255 if v1 > 255 else int(v1)
                    buf[idx + 2] = 255 if v2 > 255 else int(v2)
        proc.stdin.write(_encode_png(W, H, buf))
    proc.stdin.close()
    code = proc.wait()
    if code != 0:
        raise RuntimeError(f"ffmpeg failed to encode overlay clip (exit {code})")
    return output_path


def get_generated_overlay(
    cache_dir: Path,
    count: int = 110,
    speed: float = 1.0,
    direction: str = "up",
    size: float = 1.0,
    twinkle: float = 1.0,
) -> tuple[Path, ParticleParams]:
    """Return a cached clip path for the requested particle parameters."""
    params = normalize_params(count, speed, direction, size, twinkle)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"particles_{_params_hash(params)}.mp4"
    if path.is_file() and path.stat().st_size > 0:
        return path, params
    tmp = path.with_suffix(".tmp.mp4")
    render_overlay_clip(params, tmp)
    tmp.replace(path)
    return path, params
