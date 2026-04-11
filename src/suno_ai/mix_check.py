"""Self-critique tool — compare an LMMS edit against its source track.

Usage:
    python -m suno_ai.mix_check <source.wav> <edit_render.wav>

Reports what actually changed so I can decide if the edit is worth keeping.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np


@dataclass
class MixDiff:
    """Spectral/rhythmic diff between original and edited track."""

    duration_match: bool
    rms_delta_db: float
    band_deltas: dict[str, float]
    onset_delta: int  # more onsets = more rhythmic activity
    verdict: str
    warnings: list[str]


def check_mix(source_path: str, edit_path: str) -> MixDiff:
    """Compare a source track with a mixed/edited version."""
    y_src, sr = librosa.load(source_path, sr=22050)
    y_edit, _ = librosa.load(edit_path, sr=22050)

    # Trim to same length
    min_len = min(len(y_src), len(y_edit))
    y_src = y_src[:min_len]
    y_edit = y_edit[:min_len]

    duration_match = abs(len(y_src) - len(y_edit)) < sr  # within 1s

    # RMS loudness
    rms_src = np.sqrt(np.mean(y_src ** 2))
    rms_edit = np.sqrt(np.mean(y_edit ** 2))
    rms_delta = 20 * np.log10(rms_edit + 1e-10) - 20 * np.log10(rms_src + 1e-10)

    # Frequency bands
    S_src = np.abs(librosa.stft(y_src))
    S_edit = np.abs(librosa.stft(y_edit))
    freqs = librosa.fft_frequencies(sr=sr)

    bands = {
        "sub (20-60)": (20, 60),
        "bass (60-250)": (60, 250),
        "low_mid (250-500)": (250, 500),
        "mid (500-2k)": (500, 2000),
        "upper_mid (2-4k)": (2000, 4000),
        "presence (4-8k)": (4000, 8000),
        "air (8-11k)": (8000, 11000),
    }
    band_deltas = {}
    for name, (lo, hi) in bands.items():
        mask = (freqs >= lo) & (freqs < hi)
        if mask.any():
            e_src = 20 * np.log10(np.mean(S_src[mask, :]) + 1e-10)
            e_edit = 20 * np.log10(np.mean(S_edit[mask, :]) + 1e-10)
            band_deltas[name] = float(e_edit - e_src)

    # Onset count
    onset_src = len(librosa.onset.onset_detect(y=y_src, sr=sr))
    onset_edit = len(librosa.onset.onset_detect(y=y_edit, sr=sr))
    onset_delta = onset_edit - onset_src

    # Warnings
    warnings = []
    if abs(rms_delta) > 2:
        warnings.append(f"RMS changed {rms_delta:+.1f}dB — too much")
    if band_deltas.get("sub (20-60)", 0) > 1:
        warnings.append("Sub bass got LOUDER — you added something low, STOP")
    if band_deltas.get("bass (60-250)", 0) > 1:
        warnings.append("Bass got louder — check if fighting the original")
    for band, delta in band_deltas.items():
        if abs(delta) > 3:
            warnings.append(f"{band}: {delta:+.1f}dB — significant shift")

    # Verdict
    any_change = any(abs(d) > 0.5 for d in band_deltas.values()) or abs(rms_delta) > 0.5
    if not any_change:
        verdict = "NO AUDIBLE CHANGE — layers too quiet or not rendered"
    elif len(warnings) > 2:
        verdict = "RISKY — multiple significant changes"
    elif len(warnings) > 0:
        verdict = "REVIEW — some notable shifts"
    else:
        verdict = "CLEAN — subtle, additive, won't fight the original"

    return MixDiff(
        duration_match=duration_match,
        rms_delta_db=float(rms_delta),
        band_deltas=band_deltas,
        onset_delta=onset_delta,
        verdict=verdict,
        warnings=warnings,
    )


def print_diff(diff: MixDiff) -> None:
    print(f"\n=== MIX CHECK ===")
    print(f"Duration match: {diff.duration_match}")
    print(f"RMS delta: {diff.rms_delta_db:+.2f} dB")
    print(f"Onset delta: {diff.onset_delta:+d}")
    print(f"\nBand changes:")
    for band, delta in diff.band_deltas.items():
        flag = " ◄" if abs(delta) > 1.5 else ""
        print(f"  {band:22s} {delta:+6.2f} dB{flag}")
    if diff.warnings:
        print(f"\nWARNINGS:")
        for w in diff.warnings:
            print(f"  ⚠️  {w}")
    print(f"\nVERDICT: {diff.verdict}\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python -m suno_ai.mix_check <source.wav> <edit_render.wav>")
        sys.exit(1)
    diff = check_mix(sys.argv[1], sys.argv[2])
    print_diff(diff)
