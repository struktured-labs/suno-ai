"""Review adjacent Quintra note attacks in a full mix and NR51=0x21 capture."""
import argparse
import csv
import json

import numpy as np
import soundfile as sf


def row_times(log, count):
    """sbhost trims through the first frame and stops at the next row 1."""
    changes = []
    last = None
    for frame in csv.DictReader(log):
        row = int(frame["song_row"])
        if row != last:
            changes.append((row, int(frame["frame"])))
            last = row
    if count < 2 or [r for r, _ in changes] != [(i + 1) % count for i in range(count + 1)]:
        raise ValueError("expected one complete loop including the return to row 1")
    times = np.array([f for _, f in changes]) / 59.7275
    if np.any(np.diff(times) <= 0):
        raise ValueError("non-monotonic frame log")
    return np.maximum(0, times - times[0] - 1 / 59.7275)


def levels(audio, rate, starts):
    # Same unweighted window as the Quintra soundtrack comparison.
    indices = np.floor((starts[:, None] + [.003, .035]) * rate).astype(int)
    return np.array([10 * np.log10(np.mean(audio[a:b] ** 2) + 1e-11)
                     for a, b in indices])


def review(rows, times, mix, split, threshold=5):
    if rows.ndim != 2 or rows.shape[1] != 4 or len(rows) + 1 != len(times):
        raise ValueError("expected four score bytes per row and a loop timestamp")
    if not np.issubdtype(rows.dtype, np.integer) or rows.min() < 0 or rows.max() > 255:
        raise ValueError("expected integer score bytes")
    if split[0].ndim != 2 or split[0].shape[1] != 2:
        raise ValueError("need stereo CH2 left, CH1 right")
    for audio, rate in (mix, split):
        if abs(len(audio) / rate - times[-1]) > .05 or not np.isfinite(audio).all():
            raise ValueError("invalid or mismatched capture duration")
        if len(audio) / rate < times[-2] + .035:
            raise ValueError("incomplete last attack window")
    result = {}
    for channel, name in enumerate(("lead", "counter")):
        idx = np.flatnonzero((rows[:, channel] & 127) > 1)
        starts = times[idx]
        voice = levels(split[0][:, channel], split[1], starts)
        full = levels(mix[0], mix[1], starts)
        hits = []
        for j in range(1, len(idx)):
            if starts[j] - starts[j - 1] >= .35:
                continue
            dv, dm = voice[j] - voice[j - 1], full[j] - full[j - 1]
            if max(abs(dv), abs(dm)) <= threshold:
                continue
            pair = idx[j - 1:j + 1]
            hits.append(dict(row=int(idx[j]), seconds=round(float(starts[j]), 3),
                             voice_db=round(float(dv), 2), mix_db=round(float(dm), 2),
                             drums=(rows[pair, 3] & 127).tolist()))
        result[name] = dict(attacks=len(idx), jumps=hits,
                            quiet_rows=idx[voice < -60].tolist())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("score", help="N x 4 integer .npy, in playback order")
    parser.add_argument("frames", type=argparse.FileType("r"))
    parser.add_argument("mix")
    parser.add_argument("split")
    args = parser.parse_args()
    rows = np.load(args.score, allow_pickle=False)
    times = row_times(args.frames, len(rows))
    print(json.dumps(review(rows, times, sf.read(args.mix), sf.read(args.split)), indent=2))


if __name__ == "__main__":
    main()
