"""Find stretches where the Suno arrangement loses a part or its pulse in GBC playback."""
import argparse
import json
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from check_attacks import row_times


def mono(path):
    audio, rate = sf.read(path, always_2d=True, dtype="float32")
    if not len(audio) or not np.isfinite(audio).all():
        raise ValueError(f"empty or invalid audio {path}")
    return audio.mean(axis=1), rate


def peaks(path, centers):
    """Dominant resolved peaks on the MIDI grid in 100 ms windows."""
    x, rate = mono(path)
    d = gcd(rate, 12000)
    x = resample_poly(x, 12000 // d, rate // d)
    if centers.min() < 0 or centers.max() > len(x) / 12000 + 1.5:
        raise ValueError(f"check source alignment or length of {path}")
    x = np.pad(x, (600, 20000))
    out = []
    for block in np.array_split(centers, 1 + len(centers) // 200):
        indices = np.rint(block[:, None] * 12000).astype(int) + np.arange(1200)
        spectrum = abs(np.fft.rfft(x[indices] * np.hanning(1200), 4096)) / 300
        middle = spectrum[:, 1:-1]
        a, b = np.where((middle > spectrum[:, :-2]) & (middle > spectrum[:, 2:]))
        b += 1
        midi = np.rint(69 + 12 * np.log2(b * 12000 / 4096 / 440)).astype(int)
        keep = (midi >= 54) & (midi < 92)
        v = np.zeros((len(block), 92))
        np.maximum.at(v, (a[keep], midi[keep]), spectrum[a[keep], b[keep]])
        out.append(v)
    return np.vstack(out)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-10)


def chroma(x):
    v = np.zeros((len(x), 12))
    for note in range(54, 92):
        v[:, note % 12] += x[:, note] ** 1.6
    return unit(v)


def energy(path, t):
    x, rate = sf.read(path, always_2d=True, dtype="float32")
    if x.shape[1] != 2 or abs(len(x) / rate - t[-1]) > .05 or not np.isfinite(x).all():
        raise ValueError(f"check stereo capture and loop length of {path}")
    indices = np.rint(t * rate).astype(int)
    return np.array([np.std(x[i:j], axis=0) for i, j in zip(indices, indices[1:])])


def drum_envelope(path):
    x, rate = mono(path)
    size = round(rate * .01)
    env = np.std(x[:len(x) // size * size].reshape(-1, size), axis=1)
    return env / max(np.percentile(env, 90), .0001), size / rate


def event(kind, i, j, times, **values):
    return dict(kind=kind, rows=[int(i), int(j)],
                times={k: [round(float(t[i]), 3), round(float(t[j]), 3)]
                       for k, t in times.items()},
                **{k: round(float(v), 3) for k, v in values.items()})


def drum_gaps(rows, times, envelope, dt, offset, channels):
    """Skip the first 100 ms of decay and the last 60 ms before the next hit."""
    t = times["normal"]
    hits = rows[:, 3] & 127
    for kind, mask in (("drum_gap", hits > 0), ("kick_snare_gap", (hits > 0) & (hits <= 8))):
        edges = np.r_[0, np.flatnonzero(mask), len(rows)]
        for i, j in zip(edges, edges[1:]):
            if t[j] - t[i] < .5 or (kind == "kick_snare_gap" and not hits[i + 1:j].any()):
                continue
            left = max(0, round((t[i] + .1 + offset) / dt))
            right = round((t[j] - .06 + offset) / dt)
            part = envelope[left:right]
            if len(part) < .7 * (right - left) or not len(part):
                continue
            active = np.mean(part > .65)
            if active <= .1:
                continue
            quiet = {}
            for key, power in channels.items():
                sel = (times[key][:-1] >= times[key][i] + .1) & (times[key][:-1] < times[key][j] - .06)
                if sel.any():
                    quiet[key + "_kit_db"] = 10 * np.log10(np.mean(power[sel] ** 2) + 1e-11)
            yield event(kind, i, j, times, source_active=active, **quiet)


def phrases(source, stem, mix, pulses, times, step):
    """Review one- and two-phrase windows. Allow a common shift of up to four slots."""
    ref, target = chroma(source), chroma(mix)
    level = source[:, 60:].max(1)
    med = max(np.median(level), .001)
    stem_level = stem[:, 60:].max(1)
    stem_med = max(np.median(stem_level), .001)
    for width in (8, 16, 32):
        if len(source) < width:
            continue
        for i in sorted(set(range(0, len(source) - width + 1, 2)) | {len(source) - width}):
            j = i + width
            if np.mean(level[i:j] > .32 * med) < .68:
                continue
            a, b = i * step, j * step
            heard = target[i:j]
            sim, lag = max((np.mean((heard * ref[i+k:j+k]).sum(1)), k)
                           for k in range(-4, 5) if i+k >= 0 and j+k <= len(ref))
            src = ref[i+lag:j+lag]
            chord = unit(heard.sum(0)) @ unit(src.sum(0))
            quiet = np.mean(pulses[a:b].max(1) < .001)
            active = np.mean(stem_level[i:j] > .32 * stem_med)
            # Separated melodic stems help reject bass harmonics during breakdowns.
            if active < .65:
                continue
            if quiet >= .35:
                yield event("pulse_gap", a, b, times, quiet_fraction=quiet)
            if sim < .55 and chord < .65:
                yield event("harmony", a, b, times, similarity=sim, chord=chord, lag=lag)
            def leaps(v):
                return np.mean(abs(np.diff(v[:, 60:].argmax(1))) >= 7)
            extra = leaps(mix[i:j]) - max(leaps(source[i+lag:j+lag]), leaps(stem[i:j]))
            if extra >= .35:
                yield event("excess_motion", a, b, times, excess=extra)


def scan(entry):
    rows = np.load(entry["score"], allow_pickle=False)
    step = entry["step"]
    if (rows.ndim != 2 or rows.shape[1] != 4 or not np.issubdtype(rows.dtype, np.integer)
            or not len(rows) or rows.min() < 0 or rows.max() > 255
            or not isinstance(step, int) or step < 1 or len(rows) % step):
        raise ValueError("expected complete subdivisions of four-byte score rows")
    versions = entry["versions"]
    times = {}
    for key, v in versions.items():
        with open(v["frames"]) as log:
            times[key] = row_times(log, len(rows))
    def centers(t):
        return (t[:-step:step] + t[step::step]) / 2
    t = times["normal"]
    source = peaks(entry["take"], centers(t) + entry.get("offset", 0))
    if "stem" in entry:
        stem = np.load(entry["stem"], allow_pickle=False)
        if (stem.ndim != 2 or len(stem) != len(rows) or stem.shape[1] < 92
                or not np.isfinite(stem).all() or stem.min() < 0):
            raise ValueError("expected aligned nonnegative MIDI strengths per score row")
        stem = stem[::step, :92]
    else:
        stem = source
    flags, kits = [], {}
    hits = (rows[:, 3] & 127) != 0
    for key, v in versions.items():
        clock = times[key]
        if abs(sf.info(v["mix"]).duration - clock[-1]) > .05:
            raise ValueError(f"truncated or mismatched mix for {key}")
        mix = peaks(v["mix"], centers(clock))
        pulse = energy(v["pulses"], clock)
        kits[key] = energy(v["rhythm"], clock)[:, 1]
        for i in np.flatnonzero(hits & (kits[key] < .001)):
            flags.append(dict(version=key, **event("quiet_hit", i, i + 1, times)))
        for item in phrases(source, stem, mix, pulse, times, step):
            flags.append(dict(version=key, **item))
    env, dt = drum_envelope(entry["drums"])
    offset = entry["drum_offset"]
    if len(env) * dt - offset < t[-1] - 1.5:
        raise ValueError("truncated drum stem")
    flags.extend(drum_gaps(rows, times, env, dt, offset, kits))
    return dict(rows=len(rows), step=step, hits=int(hits.sum()), versions=sorted(versions),
                separated="stem" in entry, flags=flags)


def compare(current, previous):
    if current.keys() != previous.keys():
        raise ValueError("track list changed")
    def key(f):
        return f["kind"], f.get("version"), tuple(f["rows"])
    for n, row in current.items():
        if any(row[k] != previous[n][k] for k in ("versions", "rows", "step", "separated")):
            raise ValueError(f"{n}: coverage changed")
        old = {key(f) for f in previous[n]["flags"]}
        row["new"] = [f for f in row["flags"] if key(f) not in old]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--fail-on-new", action="store_true")
    args = parser.parse_args()
    if args.fail_on_new and not args.baseline:
        parser.error("--fail-on-new requires --baseline")
    result = {}
    for entry in json.loads(args.manifest.read_text()):
        name = entry["slug"]
        if name in result:
            parser.error(f"duplicate track {name}")
        result[name] = scan(entry)
    if not result:
        parser.error("empty manifest")
    if args.baseline:
        compare(result, json.loads(args.baseline.read_text()))
    print(json.dumps(result, indent=2))
    if args.fail_on_new and any(r["new"] for r in result.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
