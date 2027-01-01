#!/usr/bin/env python3
"""Generate SRT subtitles and word-level timestamps from narration_full.mp3 using faster-whisper."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_AUDIO = BASE_DIR / "audio" / "narration_full.mp3"
DEFAULT_SRT = BASE_DIR / "audio" / "subtitles.srt"
DEFAULT_WORDS = BASE_DIR / "audio" / "word_timings.json"


def format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Génère des sous-titres SRT avec faster-whisper.")
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO)
    parser.add_argument("--srt", type=Path, default=DEFAULT_SRT)
    parser.add_argument("--words", type=Path, default=DEFAULT_WORDS)
    parser.add_argument("--model", default="base", help="Modèle faster-whisper (base ou small en cache local).")
    parser.add_argument("--language", default="fr")
    args = parser.parse_args()

    if not args.audio.is_file():
        print(
            f"ERREUR : audio introuvable ({args.audio}). Exécutez d'abord generate_audio.py.",
            file=sys.stderr,
        )
        return 1

    from faster_whisper import WhisperModel  # type: ignore[import-not-found]

    print(f"Chargement faster-whisper ({args.model}, cpu/int8)...")
    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        str(args.audio),
        language=args.language,
        word_timestamps=True,
        vad_filter=True,
    )

    srt_lines: list[str] = []
    words_payload: list[dict] = []

    for idx, seg in enumerate(segments, start=1):
        text = seg.text.strip()
        if not text:
            continue
        srt_lines.extend([
            str(idx),
            f"{format_srt_ts(seg.start)} --> {format_srt_ts(seg.end)}",
            text,
            "",
        ])
        for w in (seg.words or []):
            words_payload.append({
                "word": w.word.strip(),
                "start": round(float(w.start), 3),
                "end": round(float(w.end), 3),
                "probability": round(float(w.probability), 3),
            })

    args.srt.parent.mkdir(parents=True, exist_ok=True)
    args.srt.write_text("\n".join(srt_lines), encoding="utf-8")
    args.words.write_text(
        json.dumps(
            {
                "language": info.language,
                "duration": round(float(info.duration), 3),
                "words": words_payload,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"OK : {args.srt} ({len(words_payload)} mots horodatés dans {args.words})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
