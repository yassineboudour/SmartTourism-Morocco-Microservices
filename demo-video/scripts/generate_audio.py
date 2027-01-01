#!/usr/bin/env python3
"""Generate French voice-over clips using Edge-TTS and assemble them on a 150s timeline via FFmpeg.

Requirements:
    python -m pip install edge-tts
    ffmpeg in PATH (or Playwright's bundled ffmpeg-win64.exe on Windows)
"""
from __future__ import annotations

import asyncio
import glob
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

BASE_DIR = Path(__file__).resolve().parents[1]
NARRATION_PATH = BASE_DIR / "narration.json"
AUDIO_DIR = BASE_DIR / "audio"
DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def find_ffmpeg() -> str:
    """Locate ffmpeg in PATH or fallback to Playwright's bundled binary."""
    hit = shutil.which("ffmpeg")
    if hit:
        return hit
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates = sorted(
            glob.glob(os.path.join(local_app, "ms-playwright", "ffmpeg-*", "ffmpeg-win64.exe")),
            reverse=True,
        )
        if candidates:
            return candidates[0]
    raise FileNotFoundError(
        "ffmpeg introuvable. Installez-le via 'winget install Gyan.FFmpeg' ou ajoutez-le au PATH."
    )


def probe_duration(ffmpeg_bin: str, audio_path: Path) -> float:
    """Read media duration (seconds) from ffmpeg stderr."""
    res = subprocess.run(
        [ffmpeg_bin, "-i", str(audio_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )
    match = DURATION_RE.search(res.stderr)
    if not match:
        return 0.0
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


async def synthesize_scene(edge_tts, scene: dict, voice: str, rate: str, pitch: str, out_path: Path) -> None:
    communicate = edge_tts.Communicate(text=scene["text"], voice=voice, rate=rate, pitch=pitch)
    await communicate.save(str(out_path))


def assemble_track(ffmpeg_bin: str, scenes: list[dict], clip_paths: list[Path], total_s: float, out_path: Path) -> None:
    """Place each scene MP3 at its exact start offset (ms) using FFmpeg adelay + amix."""
    cmd = [ffmpeg_bin, "-y"]
    for clip in clip_paths:
        cmd.extend(["-i", str(clip)])

    filters = []
    labels = []
    for idx, scene in enumerate(scenes):
        delay_ms = max(0, int(round(float(scene["start"]) * 1000)))
        label = f"s{idx}"
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},apad=whole_dur={total_s}[{label}]")
        labels.append(f"[{label}]")

    mix = f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0[out]"
    filters.append(mix)

    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[out]",
        "-t", str(total_s),
        "-c:a", "libmp3lame",
        "-b:a", "192k",
        str(out_path),
    ])
    subprocess.run(cmd, check=True)


async def main() -> int:
    try:
        import edge_tts  # type: ignore[import-not-found]
    except ImportError:
        print(
            "ERREUR : 'edge-tts' n'est pas installé.\n"
            "Installez-le avec : python -m pip install edge-tts",
            file=sys.stderr,
        )
        return 1

    data = json.loads(NARRATION_PATH.read_text(encoding="utf-8"))
    voice = os.environ.get("EDGE_TTS_VOICE", data.get("voice", "fr-FR-HenriNeural"))
    rate = data.get("rate", "+0%")
    pitch = data.get("pitch", "+0Hz")
    total_s = float(data.get("total_duration_s", 150))
    scenes = data["scenes"]

    ffmpeg_bin = find_ffmpeg()
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    clip_paths: list[Path] = []
    overflows = 0

    print(f"Synthèse Edge-TTS ({voice}, rate={rate}, {len(scenes)} scènes, cible {total_s:.0f}s)...")
    for scene in scenes:
        clip_path = AUDIO_DIR / f"{scene['id']}.mp3"
        window = float(scene["end"]) - float(scene["start"])
        await synthesize_scene(edge_tts, scene, voice, rate, pitch, clip_path)
        dur = probe_duration(ffmpeg_bin, clip_path)
        status = "OK" if dur <= window + 0.15 else "OVERFLOW"
        if status == "OVERFLOW":
            overflows += 1
        print(
            f"  - {scene['id']} ({scene['start']}s -> {scene['end']}s, fenêtre {window:.1f}s) : "
            f"{dur:.2f}s [{status}] — {scene['title']}"
        )
        clip_paths.append(clip_path)

    full_path = AUDIO_DIR / "narration_full.mp3"
    print(f"Assemblage audio via {ffmpeg_bin} -> {full_path}")
    assemble_track(ffmpeg_bin, scenes, clip_paths, total_s, full_path)
    full_dur = probe_duration(ffmpeg_bin, full_path)
    print(f"OK : {full_path} (durée totale : {full_dur:.2f}s, dépassements : {overflows})")
    return 0 if overflows == 0 else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
