"""Chop an audio file into a pitched sample bank — with specialist extractors.

The unit of interaction:
    bank = extract(audio_path, kind="bass" | "drums" | "melody" | "fx" | "auto")

Each kind uses a strategy tuned for its sound family:

- **BassBankExtractor**: onset-slice, low-freq pitch detection (torchcrepe-style
  via librosa.pyin with bass-appropriate windows), long-sustain samples.
  Every sample tagged with root MIDI for pitch-shifted playback.

- **DrumBankExtractor**: transient-slice (aggressive onset backtrack), frequency
  band classification (sub/low/mid/high) → GM drum note mapping (kick/snare/hat/
  cymbal). No pitch detection; velocity comes from peak.

- **MelodyBankExtractor**: phrase-level chopping (longer segments, 1-4 beats),
  pitch detection in the melodic range, polyphonic-tolerant.

- **FXBankExtractor**: duration-based chopping, spectral signature, no pitch tag.
  For risers, impacts, sweeps, noise textures.

All extractors emit a Bank with the same schema so downstream LMMS code is uniform.
The Bank carries structure hints (section, groove, key, BPM) so the instrument
can be used intelligently.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import librosa
import numpy as np
import soundfile as sf


BANKS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "output" / "banks"

BankKind = Literal["bass", "drums", "melody", "fx", "auto"]


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class Sample:
    """One chopped sample with metadata."""

    path: str                   # relative to bank dir
    start_s: float              # where in source audio
    duration_s: float
    root_midi: int              # MIDI note for playback mapping
    root_note: str              # e.g. "F3", "kick", "snare"
    peak_db: float
    rms_db: float
    confidence: float           # 0-1 — pitch detection confidence, or drum class conf
    kind: str                   # "pitched", "drum", "fx", "phrase"
    classification: str = ""    # optional sub-type: "kick" / "snare" / "hat" / "phrase" / etc.


@dataclass
class Bank:
    """A sample bank built from one source file, one kind."""

    name: str
    kind: BankKind              # bass / drums / melody / fx
    source: str
    source_key: str
    source_bpm: float
    bank_dir: str
    samples: list[Sample] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(
            {
                "name": self.name,
                "kind": self.kind,
                "source": self.source,
                "source_key": self.source_key,
                "source_bpm": self.source_bpm,
                "bank_dir": self.bank_dir,
                "samples": [asdict(s) for s in self.samples],
            },
            indent=2,
        )

    @classmethod
    def from_json(cls, path: str | Path) -> "Bank":
        path = Path(path)
        d = json.loads(path.read_text())
        samples = [Sample(**s) for s in d.pop("samples", [])]
        return cls(**d, samples=samples)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _db(x: float) -> float:
    return float(20 * np.log10(max(abs(x), 1e-10)))


def _detect_pitch(
    y: np.ndarray,
    sr: int,
    fmin_hz: float = 65.0,    # C2 — appropriate for bass
    fmax_hz: float = 1046.0,  # C6 — plenty for melodies
    frame_length: int = 4096,
) -> tuple[int, float]:
    """Return (midi_note, confidence). Uses librosa.pyin with appropriate window.

    frame_length needs to be at least 2x the period of fmin_hz to detect it reliably.
    For fmin=65Hz at 44100Hz: period = 678 samples, need >= 1356. 4096 is safe.
    """
    try:
        f0, voiced_flag, voiced_probs = librosa.pyin(
            y,
            fmin=fmin_hz,
            fmax=fmax_hz,
            sr=sr,
            frame_length=frame_length,
            hop_length=frame_length // 4,
        )
        voiced = f0[~np.isnan(f0)]
        if len(voiced) == 0:
            return (-1, 0.0)
        f0_med = float(np.median(voiced))
        midi = int(round(librosa.hz_to_midi(f0_med)))
        confidence = float(np.mean(voiced_probs[voiced_flag]))
        return midi, confidence
    except Exception:
        return (-1, 0.0)


def _load_source(src: Path) -> tuple[np.ndarray, np.ndarray, int, float, str, float]:
    """Load mono + stereo and compute source-level metadata."""
    y_mono, sr = librosa.load(src, sr=44100, mono=True)
    y_stereo, _ = librosa.load(src, sr=44100, mono=False)
    if y_stereo.ndim == 1:
        y_stereo = np.stack([y_stereo, y_stereo])

    tempo, _ = librosa.beat.beat_track(y=y_mono, sr=sr)
    bpm = float(tempo[0]) if hasattr(tempo, "__len__") else float(tempo)
    chroma = librosa.feature.chroma_cqt(y=y_mono, sr=sr)
    keys = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    key = keys[int(np.argmax(np.mean(chroma, axis=1)))]

    duration = len(y_mono) / sr
    return y_mono, y_stereo, sr, bpm, key, duration


def _write_sample(
    output_dir: Path, filename: str, y_stereo: np.ndarray, sr: int,
    start_s: float, end_s: float,
) -> Path:
    start_i = int(start_s * sr)
    end_i = int(end_s * sr)
    seg = y_stereo[:, start_i:end_i].T
    path = output_dir / filename
    sf.write(str(path), seg, sr, subtype="PCM_16")
    return path


# ---------------------------------------------------------------------------
# Base + specialist extractors
# ---------------------------------------------------------------------------


class BaseExtractor:
    kind: BankKind = "auto"
    min_duration_s: float = 0.15
    max_duration_s: float = 2.5
    min_rms_db: float = -40
    max_samples: int = 32

    def extract(self, source_audio: str | Path, bank_name: str | None = None) -> Bank:
        src = Path(source_audio)
        if bank_name is None:
            bank_name = f"{src.stem}_{self.kind}"
        output_dir = BANKS_DIR / bank_name
        output_dir.mkdir(parents=True, exist_ok=True)

        y_mono, y_stereo, sr, bpm, key, dur = _load_source(src)
        bank = Bank(
            name=bank_name,
            kind=self.kind,
            source=str(src),
            source_key=key,
            source_bpm=bpm,
            bank_dir=str(output_dir),
        )

        segments = self._find_segments(y_mono, sr, dur)
        scored = self._score_segments(segments, y_mono, sr)
        kept = self._filter_and_rank(scored)

        for i, s in enumerate(kept):
            sample = self._build_sample(i, s, output_dir, y_stereo, sr)
            bank.samples.append(sample)

        (output_dir / "manifest.json").write_text(bank.to_json())
        return bank

    # Subclasses override these
    def _find_segments(
        self, y: np.ndarray, sr: int, dur: float
    ) -> list[tuple[float, float]]:
        raise NotImplementedError

    def _score_segments(
        self, segments: list[tuple[float, float]], y: np.ndarray, sr: int
    ) -> list[dict]:
        out = []
        for start_s, end_s in segments:
            seg = y[int(start_s * sr) : int(end_s * sr)]
            if len(seg) < int(self.min_duration_s * sr):
                continue
            rms = float(np.sqrt(np.mean(seg ** 2)))
            rms_db = _db(rms)
            if rms_db < self.min_rms_db:
                continue
            peak_db = _db(float(np.max(np.abs(seg))))
            out.append(
                {
                    "start_s": start_s,
                    "end_s": end_s,
                    "duration_s": end_s - start_s,
                    "seg": seg,
                    "rms_db": rms_db,
                    "peak_db": peak_db,
                }
            )
        return out

    def _filter_and_rank(self, scored: list[dict]) -> list[dict]:
        scored.sort(key=lambda x: x["rms_db"], reverse=True)
        scored = scored[: self.max_samples]
        scored.sort(key=lambda x: x["start_s"])
        return scored

    def _build_sample(
        self, i: int, s: dict, output_dir: Path, y_stereo: np.ndarray, sr: int
    ) -> Sample:
        raise NotImplementedError


class BassExtractor(BaseExtractor):
    """Specialist: bass stems. Long-sustain samples, pitch-detected in bass range."""

    kind: BankKind = "bass"
    min_duration_s = 0.25
    max_duration_s = 3.0
    min_rms_db = -35
    max_samples = 16

    def _find_segments(self, y, sr, dur):
        # Onset with generous spacing to get sustained notes
        onset_frames = librosa.onset.onset_detect(
            y=y, sr=sr, hop_length=512, backtrack=True,
            wait=20,  # min 20 frames between onsets (~230ms)
            units="frames",
        )
        onset_times = librosa.frames_to_time(onset_frames, sr=sr, hop_length=512)
        if len(onset_times) == 0:
            return [(0.0, min(self.max_duration_s, dur))]
        segments = []
        for i, start in enumerate(onset_times):
            end = onset_times[i + 1] if i + 1 < len(onset_times) else dur
            duration = min(end - start, self.max_duration_s)
            segments.append((float(start), float(start + duration)))
        return segments

    def _build_sample(self, i, s, output_dir, y_stereo, sr):
        midi, conf = _detect_pitch(
            s["seg"], sr,
            fmin_hz=librosa.note_to_hz("C1"),  # 32.7 Hz — for deep sub
            fmax_hz=librosa.note_to_hz("C4"),  # 261 Hz — top of bass range
            frame_length=8192,  # big window for low-freq detection
        )
        if midi < 0:
            # No pitch — fall back to C2 (safe bass root)
            midi, conf = 36, 0.0
        note_name = librosa.midi_to_note(midi)
        safe = note_name.replace("#", "s")
        filename = f"{i:02d}_{safe}_{int(s['start_s']):04d}s.wav"
        _write_sample(output_dir, filename, y_stereo, sr, s["start_s"], s["end_s"])
        return Sample(
            path=filename,
            start_s=s["start_s"],
            duration_s=s["duration_s"],
            root_midi=midi,
            root_note=note_name,
            peak_db=s["peak_db"],
            rms_db=s["rms_db"],
            confidence=conf,
            kind="pitched",
            classification="bass",
        )


class DrumExtractor(BaseExtractor):
    """Specialist: drum stems. Transient slicing + band-based classification.

    Stratified sampling: keeps top-K per drum class (kick/snare/hat/crash/tom)
    so a busy kick-heavy stem doesn't crowd out the quieter snares and hats.
    """

    kind: BankKind = "drums"
    min_duration_s = 0.05
    max_duration_s = 0.8
    min_rms_db = -50
    max_samples = 40        # bigger pool since we stratify
    per_class_cap = 6       # max samples per drum class

    # GM drum note map
    GM_KICK = 36
    GM_SNARE = 38
    GM_CLOSED_HAT = 42
    GM_OPEN_HAT = 46
    GM_CRASH = 49
    GM_LOW_TOM = 41
    GM_MID_TOM = 45

    def _find_segments(self, y, sr, dur):
        # Aggressive onset detection for drums
        onset_frames = librosa.onset.onset_detect(
            y=y, sr=sr, hop_length=256,
            backtrack=True,
            wait=5,  # allow tight spacing
            pre_avg=10, post_avg=10,
            delta=0.1,
            units="frames",
        )
        onset_times = librosa.frames_to_time(onset_frames, sr=sr, hop_length=256)
        if len(onset_times) == 0:
            return []
        segments = []
        for i, start in enumerate(onset_times):
            # For drums, each hit is short — cap at 500ms regardless of next onset
            end = min(
                onset_times[i + 1] if i + 1 < len(onset_times) else dur,
                start + self.max_duration_s,
            )
            segments.append((float(start), float(end)))
        return segments

    def _classify_drum(self, seg: np.ndarray, sr: int) -> tuple[int, str, float]:
        """Classify a drum hit by frequency band energy.

        Returns (gm_midi, class_name, confidence).

        Classification order matters — we check the most distinctive signatures first.
        Tuned against real dubstep drum stems:
        - Kick: dominated by sub (<120Hz), minimal upper energy
        - Snare: mid (300-2k) + hi_mid (2-5k) energy, comparable or higher than sub
        - Hat: high (5-12k) dominant, short duration
        - Crash: high + very_high, longer duration
        - Tom: low (120-300) dominant with some mid
        """
        S = np.abs(librosa.stft(seg, n_fft=1024, hop_length=256))
        freqs = librosa.fft_frequencies(sr=sr, n_fft=1024)
        if S.size == 0:
            return (self.GM_KICK, "kick", 0.0)

        def band_energy(lo, hi):
            mask = (freqs >= lo) & (freqs < hi)
            return float(np.mean(S[mask, :])) if mask.any() else 0.0

        sub = band_energy(20, 120)
        low = band_energy(120, 300)
        mid = band_energy(300, 2000)
        hi_mid = band_energy(2000, 5000)
        high = band_energy(5000, 12000)
        very_high = band_energy(12000, 20000)

        total = sub + low + mid + hi_mid + high + very_high + 1e-10
        r = {
            "sub": sub / total,
            "low": low / total,
            "mid": mid / total,
            "hi_mid": hi_mid / total,
            "high": high / total,
            "very_high": very_high / total,
        }
        upper = r["hi_mid"] + r["high"] + r["very_high"]
        upper_high = r["high"] + r["very_high"]
        duration_s = len(seg) / sr

        # 1. Cymbals — broad upper-band spread, long decay
        if upper_high > 0.4 and duration_s > 0.15:
            return (self.GM_CRASH, "crash", upper_high)

        # 2. Hat — high-heavy, short
        if r["high"] > 0.25 and upper_high > 0.3 and duration_s < 0.3:
            return (self.GM_CLOSED_HAT, "hat", r["high"])

        # 3. Snare — mid + hi_mid dominant, either with or without sub bleed
        # The key signal: mid+hi_mid exceeds sub, OR upper is comparable to sub
        if (r["mid"] + r["hi_mid"]) > 0.35 and (r["mid"] + r["hi_mid"]) > r["sub"] * 0.8:
            return (self.GM_SNARE, "snare", r["mid"] + r["hi_mid"])

        # 4. Kick — sub-dominant AND minimal upper energy (otherwise it's a snare
        # with sub bleed from Demucs separation)
        if r["sub"] > 0.5 and upper < 0.15:
            return (self.GM_KICK, "kick", r["sub"])

        # 5. Low tom — low band dominant
        if r["low"] > 0.3 and r["sub"] < 0.4:
            return (self.GM_LOW_TOM, "low_tom", r["low"])

        # 6. Sub-dominant but with some character → call it kick anyway
        if r["sub"] > 0.3:
            return (self.GM_KICK, "kick", r["sub"] * 0.8)

        # 7. Mid-range fallback → mid tom
        return (self.GM_MID_TOM, "mid_tom", r["mid"])

    def _filter_and_rank(self, scored: list[dict]) -> list[dict]:
        """Classify each segment first, then keep top-K per class by RMS.

        This way kick-heavy stems don't crowd out snares/hats/crashes.
        """
        # Pre-classify everything
        for s in scored:
            midi, cls, conf = self._classify_drum(s["seg"], 44100)
            s["_midi"] = midi
            s["_class"] = cls
            s["_class_conf"] = conf

        # Group by class
        by_class: dict[str, list[dict]] = {}
        for s in scored:
            by_class.setdefault(s["_class"], []).append(s)

        # Keep top per_class_cap from each class by RMS
        kept: list[dict] = []
        for cls, items in by_class.items():
            items.sort(key=lambda x: x["rms_db"], reverse=True)
            kept.extend(items[: self.per_class_cap])

        # Overall cap
        kept.sort(key=lambda x: x["rms_db"], reverse=True)
        kept = kept[: self.max_samples]
        # Sort by class then time for readability
        kept.sort(key=lambda x: (x["_class"], x["start_s"]))
        return kept

    def _build_sample(self, i, s, output_dir, y_stereo, sr):
        # Pre-classified in _filter_and_rank
        midi = s.get("_midi")
        class_name = s.get("_class")
        conf = s.get("_class_conf", 0.0)
        if midi is None:
            midi, class_name, conf = self._classify_drum(s["seg"], sr)
        filename = f"{i:02d}_{class_name}_{int(s['start_s']):04d}s.wav"
        _write_sample(output_dir, filename, y_stereo, sr, s["start_s"], s["end_s"])
        return Sample(
            path=filename,
            start_s=s["start_s"],
            duration_s=s["duration_s"],
            root_midi=midi,
            root_note=class_name,
            peak_db=s["peak_db"],
            rms_db=s["rms_db"],
            confidence=conf,
            kind="drum",
            classification=class_name,
        )


class MelodyExtractor(BaseExtractor):
    """Specialist: melodic/harmonic stems. Phrase-level chopping with pitch detection."""

    kind: BankKind = "melody"
    min_duration_s = 0.3
    max_duration_s = 4.0
    min_rms_db = -38
    max_samples = 20

    def _find_segments(self, y, sr, dur):
        # Use beat-tracked 2-bar chunks as phrase candidates
        tempo, beats = librosa.beat.beat_track(y=y, sr=sr, hop_length=512)
        beat_times = librosa.frames_to_time(beats, sr=sr, hop_length=512)
        if len(beat_times) < 4:
            return [(0.0, min(dur, 4.0))]
        # Group into 2-beat phrases
        segments = []
        stride = 2
        for i in range(0, len(beat_times) - stride, stride):
            start = float(beat_times[i])
            end = float(beat_times[i + stride])
            if end - start >= self.min_duration_s:
                segments.append((start, min(end, start + self.max_duration_s)))
        return segments

    def _build_sample(self, i, s, output_dir, y_stereo, sr):
        midi, conf = _detect_pitch(
            s["seg"], sr,
            fmin_hz=librosa.note_to_hz("C3"),  # 130 Hz
            fmax_hz=librosa.note_to_hz("C7"),  # 2093 Hz
            frame_length=4096,
        )
        if midi < 0:
            midi, conf = 60, 0.0  # C4 fallback
        note_name = librosa.midi_to_note(midi)
        safe = note_name.replace("#", "s")
        filename = f"{i:02d}_{safe}_{int(s['start_s']):04d}s.wav"
        _write_sample(output_dir, filename, y_stereo, sr, s["start_s"], s["end_s"])
        return Sample(
            path=filename,
            start_s=s["start_s"],
            duration_s=s["duration_s"],
            root_midi=midi,
            root_note=note_name,
            peak_db=s["peak_db"],
            rms_db=s["rms_db"],
            confidence=conf,
            kind="phrase",
            classification="melody",
        )


class FXExtractor(BaseExtractor):
    """Specialist: FX, risers, impacts, textures. No pitch detection."""

    kind: BankKind = "fx"
    min_duration_s = 0.3
    max_duration_s = 6.0
    min_rms_db = -42
    max_samples = 16

    def _find_segments(self, y, sr, dur):
        # FX are often long sweeps — use larger window and longer wait
        onset_frames = librosa.onset.onset_detect(
            y=y, sr=sr, hop_length=1024, backtrack=True,
            wait=50,  # very wide spacing
            units="frames",
        )
        onset_times = librosa.frames_to_time(onset_frames, sr=sr, hop_length=1024)
        if len(onset_times) == 0:
            return [(0.0, min(dur, self.max_duration_s))]
        segments = []
        for i, start in enumerate(onset_times):
            end = onset_times[i + 1] if i + 1 < len(onset_times) else dur
            duration = min(end - start, self.max_duration_s)
            segments.append((float(start), float(start + duration)))
        return segments

    def _build_sample(self, i, s, output_dir, y_stereo, sr):
        # FX play at their native pitch (C4 = 60 as neutral)
        filename = f"{i:02d}_fx_{int(s['start_s']):04d}s.wav"
        _write_sample(output_dir, filename, y_stereo, sr, s["start_s"], s["end_s"])
        return Sample(
            path=filename,
            start_s=s["start_s"],
            duration_s=s["duration_s"],
            root_midi=60,
            root_note="C4",
            peak_db=s["peak_db"],
            rms_db=s["rms_db"],
            confidence=0.0,
            kind="fx",
            classification="fx",
        )


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


EXTRACTORS: dict[BankKind, type[BaseExtractor]] = {
    "bass": BassExtractor,
    "drums": DrumExtractor,
    "melody": MelodyExtractor,
    "fx": FXExtractor,
}


def _guess_kind_from_filename(src: Path) -> BankKind:
    n = src.stem.lower()
    if "drum" in n or "perc" in n:
        return "drums"
    if "bass" in n:
        return "bass"
    if "other" in n or "melo" in n or "lead" in n or "synth" in n:
        return "melody"
    if "fx" in n or "riser" in n or "impact" in n:
        return "fx"
    return "melody"  # safe default


def extract_bank(
    source_audio: str | Path,
    kind: BankKind = "auto",
    bank_name: str | None = None,
) -> Bank:
    """Top-level dispatcher: extract a sample bank with the appropriate specialist."""
    src = Path(source_audio)
    if kind == "auto":
        kind = _guess_kind_from_filename(src)
    extractor_cls = EXTRACTORS[kind]
    return extractor_cls().extract(src, bank_name=bank_name)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python -m suno_ai.live.sample_bank <audio> [kind] [name]")
        print("  kind: bass | drums | melody | fx | auto")
        sys.exit(1)

    src = sys.argv[1]
    kind = sys.argv[2] if len(sys.argv) > 2 else "auto"
    name = sys.argv[3] if len(sys.argv) > 3 else None
    bank = extract_bank(src, kind=kind, bank_name=name)

    print(f"\nBuilt {bank.kind} bank: {bank.name}")
    print(f"  Source: {bank.source}")
    print(f"  Key: {bank.source_key}, BPM: {bank.source_bpm:.0f}")
    print(f"  Samples: {len(bank.samples)}")
    print(f"  Output: {bank.bank_dir}")
    print()
    for s in bank.samples:
        conf_flag = "★" if s.confidence > 0.7 else ("·" if s.confidence > 0.3 else " ")
        print(
            f"  {conf_flag} {s.path:40s} {s.root_note:8s} "
            f"rms={s.rms_db:+5.1f}dB dur={s.duration_s:.2f}s "
            f"({s.classification})"
        )
