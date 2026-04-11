"""Deep track analysis for informed LMMS layering decisions."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import librosa
import numpy as np


@dataclass
class TrackAnalysis:
    """Complete analysis of a track for production decisions."""

    path: str
    duration: float
    bpm: float
    key: str
    total_bars: int

    # Per-bar data
    sparse_bars: list[int] = field(default_factory=list)
    busy_bars: list[int] = field(default_factory=list)
    quiet_bars: list[int] = field(default_factory=list)
    loud_bars: list[int] = field(default_factory=list)
    section_boundaries: list[int] = field(default_factory=list)

    # Frequency gaps
    treble_empty_bars: list[int] = field(default_factory=list)
    presence_empty_bars: list[int] = field(default_factory=list)

    # Harmony
    sections_harmony: list[dict] = field(default_factory=list)

    # Recommendations
    melody_bars: list[int] = field(default_factory=list)
    accent_bars: list[int] = field(default_factory=list)
    safe_treble: bool = True
    avoid_low: bool = True

    def describe(self) -> str:
        lines = [
            f"Track: {Path(self.path).stem}",
            f"Duration: {self.duration:.0f}s ({self.duration/60:.1f} min), BPM: {self.bpm:.0f}, Key: {self.key}",
            f"Bars: {self.total_bars}",
            "",
            f"Sparse bars (add melody): {self.sparse_bars[:15]}",
            f"Quiet bars (add texture): {self.quiet_bars[:15]}",
            f"Busy/loud bars (accent only): {self.busy_bars[:15]}",
            f"Section boundaries: {self.section_boundaries[:15]}",
            "",
            "Harmony by section:",
        ]
        for s in self.sections_harmony:
            lines.append(f"  Bar {s['start']:3d}-{s['end']:3d}: {s['key']} ({', '.join(s['notes'])})")
        lines.extend([
            "",
            f"Melody placement: bars {self.melody_bars[:15]}",
            f"Drum accent placement: bars {self.accent_bars[:15]}",
            f"Treble safe everywhere: {self.safe_treble}",
            f"Avoid low frequencies: {self.avoid_low}",
        ])
        return "\n".join(lines)


def analyze_track(path: str, bpm: float | None = None) -> TrackAnalysis:
    """Analyze a track for LMMS layering decisions."""
    y, sr = librosa.load(path, sr=22050)
    dur = librosa.get_duration(y=y, sr=sr)

    # BPM detection
    if bpm is None:
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(tempo[0]) if hasattr(tempo, '__len__') else float(tempo)

    spbar = (60.0 / bpm) * 4
    total_bars = int(dur / spbar)

    # Key detection
    keys = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    key_idx = int(np.argmax(np.mean(chroma, axis=1)))
    key = keys[key_idx]

    # Onset density per bar
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    onset_frames = librosa.onset.onset_detect(y=y, sr=sr, onset_envelope=onset_env)
    onset_times = librosa.frames_to_time(onset_frames, sr=sr)
    bar_onsets = {}
    for t in onset_times:
        bar = int(t / spbar)
        bar_onsets[bar] = bar_onsets.get(bar, 0) + 1
    avg_density = np.mean(list(bar_onsets.values())) if bar_onsets else 1
    sparse_bars = sorted([b for b, c in bar_onsets.items() if c < avg_density * 0.5])
    busy_bars = sorted([b for b, c in bar_onsets.items() if c > avg_density * 1.5])

    # Energy per bar
    rms = librosa.feature.rms(y=y)[0]
    rms_times = librosa.times_like(rms, sr=sr)
    bar_energy = {}
    for i, t in enumerate(rms_times):
        bar = int(t / spbar)
        if bar not in bar_energy:
            bar_energy[bar] = []
        bar_energy[bar].append(float(rms[i]))
    avg_bar_energy = {b: np.mean(e) for b, e in bar_energy.items()}
    overall_avg = np.mean(list(avg_bar_energy.values()))
    quiet_bars = sorted([b for b, e in avg_bar_energy.items() if e < overall_avg * 0.6])
    loud_bars = sorted([b for b, e in avg_bar_energy.items() if e > overall_avg * 1.3])

    # Section boundaries
    energy_seq = [avg_bar_energy.get(i, 0) for i in range(total_bars + 1)]
    energy_diff = np.diff(energy_seq)
    section_boundaries = sorted([i for i, d in enumerate(energy_diff) if abs(d) > overall_avg * 0.3])

    # Harmony per section
    sections = [0] + section_boundaries + [total_bars]
    sections_harmony = []
    for i in range(min(len(sections) - 1, 12)):
        start_s = sections[i] * spbar
        end_s = min(sections[i + 1] * spbar, dur)
        start_samp = int(start_s * sr)
        end_samp = min(int(end_s * sr), len(y))
        if end_samp - start_samp < sr:
            continue
        seg = y[start_samp:end_samp]
        try:
            seg_chroma = librosa.feature.chroma_cqt(y=seg, sr=sr)
            mean_chroma = np.mean(seg_chroma, axis=1)
            seg_key = keys[int(np.argmax(mean_chroma))]
            top3 = [keys[k] for k in np.argsort(mean_chroma)[-3:][::-1]]
            sections_harmony.append({
                "start": sections[i], "end": sections[i + 1],
                "key": seg_key, "notes": top3,
            })
        except Exception:
            pass

    # Spectral gaps
    S = np.abs(librosa.stft(y))
    freqs = librosa.fft_frequencies(sr=sr)
    n_frames = S.shape[1]
    frames_per_bar = max(1, int(n_frames / total_bars))

    def emptiest_bars(lo, hi, n=15):
        mask = (freqs >= lo) & (freqs < hi)
        band = np.mean(S[mask, :], axis=0)
        bar_e = []
        for bar in range(total_bars):
            f_s = bar * frames_per_bar
            f_e = min((bar + 1) * frames_per_bar, n_frames)
            if f_e > f_s:
                bar_e.append((bar, float(np.mean(band[f_s:f_e]))))
        bar_e.sort(key=lambda x: x[1])
        return sorted([b for b, _ in bar_e[:n]])

    treble_empty = emptiest_bars(2000, 4000)
    presence_empty = emptiest_bars(4000, 8000)

    # Sub bass check
    sub_mask = (freqs >= 20) & (freqs < 60)
    sub_energy = 20 * np.log10(np.mean(S[sub_mask, :]) + 1e-10)
    avoid_low = sub_energy > 25

    # Recommendations
    melody_bars = sorted(set(sparse_bars) & set(quiet_bars))
    if not melody_bars:
        melody_bars = sparse_bars[:10]

    return TrackAnalysis(
        path=path, duration=dur, bpm=bpm, key=key, total_bars=total_bars,
        sparse_bars=sparse_bars, busy_bars=busy_bars,
        quiet_bars=quiet_bars, loud_bars=loud_bars,
        section_boundaries=section_boundaries,
        treble_empty_bars=treble_empty, presence_empty_bars=presence_empty,
        sections_harmony=sections_harmony,
        melody_bars=melody_bars, accent_bars=busy_bars,
        safe_treble=True, avoid_low=avoid_low,
    )
