"""Compare a reviewed arpeggio with the take and two aligned full mixes."""
import argparse
from pathlib import Path

import numpy as np
import soundfile as sf


def measure(path, start, step, notes):
    """Return target pitch prominence and a normalized pitch spectrum per slot."""
    with sf.SoundFile(path) as audio:
        sr = audio.samplerate
        first = round(sr * start)
        frames = round(sr * step * len(notes))
        if first < 0 or first + frames > len(audio):
            raise ValueError(f"run outside {path}")
        audio.seek(first)
        signal = audio.read(frames, always_2d=True).mean(axis=1)
    width = round(sr * step * .76)
    size = 1 << max(width, sr // 2).bit_length()
    hz = np.fft.rfftfreq(size, 1 / sr)
    bins = np.rint(69 + 12 * np.log2(hz[1:] / 440)).astype(int)
    valid = (bins >= 48) & (bins <= 88)
    vectors = []
    for i in range(len(notes)):
        k = round((i + .10) * sr * step)
        spectrum = abs(np.fft.rfft(signal[k:k+width] * np.hanning(width), size))
        peaks = np.zeros(89)
        np.maximum.at(peaks, bins[valid], spectrum[1:][valid])
        vectors.append(peaks / max(np.linalg.norm(peaks), 1e-10))
    vectors = np.array(vectors)
    target = vectors[np.arange(len(notes)), notes]
    return target / np.maximum(vectors.max(axis=1), 1e-10), vectors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('take', 'previous', 'candidate'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--offset', type=float, default=0, help='take downbeat in seconds')
    parser.add_argument('--start', type=float, required=True, help='seconds from downbeat')
    parser.add_argument('--step', type=float, required=True, help='seconds per note')
    parser.add_argument('--notes', type=int, nargs='+', required=True, help='MIDI 48–88')
    args = parser.parse_args()
    if args.step < .05 or not all(48 <= n <= 88 for n in args.notes):
        parser.error('use step >= .05 s and notes in 48–88')
    phases = {}
    for shift in (0, -2, -1, -.5, .5, 1, 2):
        start = args.start + args.offset + shift * args.step
        try:
            levels, vectors = measure(args.take, start, args.step, args.notes)
        except ValueError:
            if shift == 0:
                raise
            continue
        phases[shift] = round(float(levels.mean()), 3)
        if shift == 0:
            reference = vectors
    print('Take mean relative amplitude by shift in slots', phases)
    for path in (args.previous, args.candidate):
        levels, vectors = measure(path, args.start, args.step, args.notes)
        similarity = (vectors * reference).sum(axis=1).mean()
        print(path, f'target {levels.mean():.3f}, spectrum cosine {similarity:.3f}',
              'weak slots (zero-based)', np.flatnonzero(levels < .5).tolist())


if __name__ == '__main__':
    main()
