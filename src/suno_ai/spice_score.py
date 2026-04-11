"""Spice scoring — detect surprise, variety, and interesting moments in a track.

Complements basic audit with measures that matter for creative production:
- Spectral variety (how much the timbre changes)
- Dynamic contrast (quiet→loud transitions)
- Harmonic novelty (key/mode shifts)
- Section density (number of distinct sections)
- Surprise moments (sudden spectral/energy jumps)
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import librosa
import numpy as np


@dataclass
class SpiceScore:
    """Creative interest score for a track."""

    name: str
    duration: float
    bpm: float
    key: str

    # Core spice metrics (all normalized 0-100)
    spectral_variety: float  # how much timbre changes over time
    dynamic_range: float     # quiet to loud contrast
    section_count: int        # distinct sections detected
    surprise_moments: list[float]  # timestamps of sudden shifts
    harmonic_novelty: float  # key/mode variation

    # Composite
    spice_total: float
    verdict: str

    # Debug
    details: dict = field(default_factory=dict)

    def summary(self) -> str:
        surprise_str = ", ".join(f"{t:.0f}s" for t in self.surprise_moments[:5])
        return (
            f"{self.verdict:8s} SPICE={self.spice_total:5.1f}  "
            f"var={self.spectral_variety:4.0f} dyn={self.dynamic_range:4.0f} "
            f"sec={self.section_count:2d} hrm={self.harmonic_novelty:4.0f} "
            f"surprises=[{surprise_str}] | {self.duration:5.1f}s {self.key} {self.bpm:.0f}bpm  {self.name}"
        )


def score_track(path: str, bpm_hint: float | None = None) -> SpiceScore:
    """Compute spice score for a track."""
    name = Path(path).stem
    y, sr = librosa.load(path, sr=22050)
    dur = librosa.get_duration(y=y, sr=sr)

    # BPM
    if bpm_hint is None:
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(tempo[0]) if hasattr(tempo, "__len__") else float(tempo)
    else:
        bpm = bpm_hint

    # Key
    keys = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    chroma_full = librosa.feature.chroma_cqt(y=y, sr=sr)
    key_idx = int(np.argmax(np.mean(chroma_full, axis=1)))
    key = keys[key_idx]

    # 1. SPECTRAL VARIETY — how much does the spectrum change over time?
    # Compute MFCC variance across time
    mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
    mfcc_var = float(np.mean(np.std(mfcc, axis=1)))
    spectral_variety = min(100, mfcc_var * 5)  # scale

    # Spectral contrast (peak-valley ratio across time)
    contrast = librosa.feature.spectral_contrast(y=y, sr=sr)
    contrast_var = float(np.mean(np.std(contrast, axis=1)))
    spectral_variety = min(100, (spectral_variety + contrast_var * 10) / 2)

    # 2. DYNAMIC RANGE — quiet to loud contrast
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=512)[0]
    rms_db = 20 * np.log10(rms + 1e-10)
    # Use 5th and 95th percentiles to avoid outliers
    q5, q95 = np.percentile(rms_db, [5, 95])
    dynamic_range = float(min(100, (q95 - q5) * 3))  # ~33dB range = 100

    # 3. SECTION COUNT — detect structural boundaries
    try:
        # Use chroma-based segmentation
        n_segments = 8
        boundaries = librosa.segment.agglomerative(chroma_full, k=n_segments)
        section_count = len(set(boundaries)) if isinstance(boundaries, np.ndarray) else n_segments
    except Exception:
        section_count = 1

    # Simpler: big energy diffs are section changes
    times = librosa.times_like(rms, sr=sr)
    rms_smooth = np.convolve(rms, np.ones(10) / 10, mode="same")
    rms_diff = np.abs(np.diff(rms_smooth))
    threshold = np.mean(rms_diff) + 2 * np.std(rms_diff)
    section_changes = [float(times[i]) for i in range(len(rms_diff)) if rms_diff[i] > threshold]
    # Deduplicate close changes
    dedup = []
    for t in section_changes:
        if not dedup or t - dedup[-1] > 4:
            dedup.append(t)
    section_count = len(dedup) + 1  # sections = changes + 1

    # 4. SURPRISE MOMENTS — sudden spectral shifts (novelty curve)
    novelty = librosa.onset.onset_strength(y=y, sr=sr, aggregate=np.median)
    novelty_times = librosa.times_like(novelty, sr=sr)
    # Find peaks above mean + 2*std
    mean_nov = np.mean(novelty)
    std_nov = np.std(novelty)
    threshold = mean_nov + 2 * std_nov
    peak_indices = [i for i in range(len(novelty)) if novelty[i] > threshold]
    # Dedupe close peaks
    surprise_times = []
    for i in peak_indices:
        t = float(novelty_times[i])
        if not surprise_times or t - surprise_times[-1] > 2:
            surprise_times.append(t)

    # 5. HARMONIC NOVELTY — how much the chroma changes
    # Compare first half vs second half
    mid = chroma_full.shape[1] // 2
    chroma_first = np.mean(chroma_full[:, :mid], axis=1)
    chroma_second = np.mean(chroma_full[:, mid:], axis=1)
    # Cosine distance
    cos_sim = np.dot(chroma_first, chroma_second) / (
        np.linalg.norm(chroma_first) * np.linalg.norm(chroma_second) + 1e-10
    )
    harmonic_novelty = float(min(100, (1 - cos_sim) * 200))

    # Also factor in chroma variance over time
    chroma_var = float(np.mean(np.std(chroma_full, axis=1)))
    harmonic_novelty = min(100, (harmonic_novelty + chroma_var * 100) / 2)

    # COMPOSITE SPICE SCORE (weighted)
    # Duration bonus: tracks need 2+ min to develop
    dur_factor = min(1.0, dur / 180)  # full credit at 3 min
    base_spice = (
        spectral_variety * 0.25
        + dynamic_range * 0.20
        + min(50, section_count * 8) * 0.20
        + min(100, len(surprise_times) * 8) * 0.20
        + harmonic_novelty * 0.15
    )
    spice_total = float(base_spice * dur_factor)

    # Verdict
    if spice_total >= 60:
        verdict = "SPICY"
    elif spice_total >= 45:
        verdict = "OK"
    elif spice_total >= 30:
        verdict = "FLAT"
    else:
        verdict = "SKIP"

    return SpiceScore(
        name=name,
        duration=float(dur),
        bpm=float(bpm),
        key=key,
        spectral_variety=float(spectral_variety),
        dynamic_range=float(dynamic_range),
        section_count=section_count,
        surprise_moments=surprise_times[:10],
        harmonic_novelty=float(harmonic_novelty),
        spice_total=spice_total,
        verdict=verdict,
        details={
            "mfcc_var": mfcc_var,
            "contrast_var": contrast_var,
            "rms_range_db": float(q95 - q5),
            "total_surprises": len(surprise_times),
            "section_changes": dedup[:10],
        },
    )


def score_batch(paths: list[str], min_duration: float = 90) -> list[SpiceScore]:
    """Score a batch of tracks, filtering out short ones."""
    results = []
    for path in paths:
        try:
            s = score_track(path)
            if s.duration >= min_duration:
                results.append(s)
        except Exception as e:
            print(f"  skip {Path(path).stem}: {e}", file=sys.stderr)
    results.sort(key=lambda s: s.spice_total, reverse=True)
    return results


def main():
    import glob

    if len(sys.argv) > 1:
        # Score specific files or glob
        pattern = sys.argv[1]
        paths = sorted(glob.glob(pattern))
    else:
        paths = sorted(glob.glob("/home/struktured/projects/suno-ai/output/necromancer-spice-*.flac"))

    if not paths:
        print("No tracks found")
        return

    print(f"Scoring {len(paths)} tracks...")
    scores = score_batch(paths)

    print(f"\n=== SPICE RANKINGS ({len(scores)} tracks, sorted by total) ===\n")
    for s in scores:
        print("  " + s.summary())

    print(f"\n=== TOP 5 SPICIEST ===\n")
    for s in scores[:5]:
        print(f"\n★ {s.name}  [{s.verdict}] score={s.spice_total:.1f}")
        print(f"  Duration: {s.duration:.0f}s, Key: {s.key}, BPM: {s.bpm:.0f}")
        print(f"  Spectral variety: {s.spectral_variety:.0f}/100")
        print(f"  Dynamic range: {s.dynamic_range:.0f}/100 ({s.details['rms_range_db']:.1f} dB)")
        print(f"  Sections: {s.section_count}")
        print(f"  Surprise moments: {len(s.surprise_moments)}")
        if s.surprise_moments:
            print(f"    at: {', '.join(f'{t:.0f}s' for t in s.surprise_moments[:6])}")
        print(f"  Harmonic novelty: {s.harmonic_novelty:.0f}/100")


if __name__ == "__main__":
    main()
