"""Rank phrase-aligned listening excerpts from a Quintra cohesion manifest."""
import argparse
import json
from pathlib import Path

import numpy as np

from scan_cohesion import energy, row_times


def pitches(codes):
    value = codes.astype(int) & 127
    value[value >= 70] -= 56
    result = np.zeros(len(value), dtype=int)
    for i, code in enumerate(value):
        if code > 1:
            result[i] = code + 22
        elif code == 1 and i:
            result[i] = result[i - 1]
    return result


def broken_chord(v):
    """Look for a repeated pitch set in rapid, changing eight-slot figures."""
    if len(v) < 8:
        return 0.
    a = np.lib.stride_tricks.sliding_window_view(v, 8)
    moving = (np.diff(a) != 0).sum(1)
    classes = (np.diff(np.sort(a % 12)) != 0).sum(1) + 1
    return float(np.mean((moving >= 6) & (a.min(1) > 0) & (classes >= 3) & (classes <= 5)))


def hook(v):
    # Favour a returning contour with a mix of short and sustained notes.
    p = v[(v > 0) & (np.diff(v, prepend=0) != 0)]
    if len(p) < 6 or len(set(p % 12)) < 3:
        return 0.
    delta = np.diff(p)
    motifs = list(map(tuple, np.lib.stride_tricks.sliding_window_view(delta, 4)))
    repetition = 1 - len(set(motifs)) / len(motifs)
    return float((v > 0).mean() * np.mean(abs(delta) <= 7)
                 * (1 + min(.45, repetition)) * min(1., np.ptp(p) / 10)
                 * min(1., len(p) / (.32 * len(v)), .68 * len(v) / len(p)))


def pick(entry):
    rows = np.load(entry["score"], allow_pickle=False)
    v = entry["versions"]["normal"]
    with open(v["frames"]) as f:
        t = row_times(f, len(rows))
    step = entry["step"]
    bar = entry.get("bar_slots", 16)
    pulse = energy(v["pulses"], t)
    sound = np.column_stack([pitches(rows[:, c]) for c in range(2)])
    sound[pulse < .001] = 0
    sound = sound[::step]
    candidates = []
    for i in range(0, len(sound) - bar * 4 + 1, bar):
        j = min(i + bar * 8, len(sound))
        lead, counter = sound[i:j].T
        a, b = i * step, j * step
        foreground = np.mean(pulse[a:b, 0] > pulse[a:b, 1])
        arp = max(broken_chord(lead), broken_chord(counter))
        candidates.append(dict(start=round(float(t[a]), 3), end=round(float(t[b]), 3),
                               arp=round(arp, 4), hook=round(hook(lead) * (.5 + .5 * foreground), 4)))
    result = {}
    for key in ("arp", "hook"):
        best = []
        for c in sorted(candidates, key=lambda c: -c[key]):
            if c[key] and all(abs(p["start"] - c["start"]) >= 6 for p in best):
                best.append(c)
            if len(best) == 3:
                break
        result[key] = best
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    print(json.dumps({e["slug"]: pick(e) for e in json.loads(args.manifest.read_text())}, indent=2))
