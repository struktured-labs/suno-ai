"""Find phrase-scale changes in pulse presence, dynamics and source coverage."""
import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

from check_attacks import levels, row_times
from combat_rows import combat
from scan_cohesion import event, mono, peaks
from scan_counter import check_gaps, pitches


def db(power):
    return 10 * np.log10(power + 1e-12)


def bands(audio, rate, t):
    """Mean full and upper-mid power per row, before any dB conversion."""
    if rate < 16000 or not np.isfinite(audio).all():
        raise ValueError("need finite audio at 16 kHz or higher")
    edges = np.rint(t * rate).astype(int)
    if edges[0] < 0 or np.any(np.diff(edges) <= 0) or edges[-1] > len(audio) + .05*rate:
        raise ValueError("invalid capture clock")
    # Permit sub-frame capture trim. Never use an empty slice.
    edges = np.minimum(edges, len(audio))
    if np.any(np.diff(edges) <= 0):
        raise ValueError("missing audio at loop end")
    def power(x):
        return np.array([np.mean(x[i:j]**2, axis=0) for i, j in zip(edges, edges[1:])])
    filt = butter(3, (2500, 6000), btype='bandpass', fs=rate, output='sos')
    return power(audio), power(sosfilt(filt, audio, axis=0))


def capture(version, t, notes):
    split, rate = sf.read(version["pulses"], always_2d=True, dtype="float32")
    mix, freq = mono(version["mix"])
    if (split.shape[1] != 2 or abs(len(split)/rate-t[-1]) > .05
            or abs(len(mix)/freq-t[-1]) > .05):
        raise ValueError("expected a matching stereo pulse capture and complete mix")
    a = np.full(notes.shape, np.nan)
    for ch in range(2):
        idx = np.flatnonzero(notes[:, ch] > 1)
        if len(idx) and t[idx[-1]]+.035 > len(split)/rate:
            raise ValueError("truncated pulse attack")
        a[idx, ch] = levels(split[:, ch], rate, t[idx])
    voice, upper = bands(split, rate, t)
    power, bright = bands(mix, freq, t)
    return dict(voice=voice, upper=upper, mix=power, bright=bright, attack=a,
                duration=np.diff(t))


def avg(x, w, span):
    return np.average(x[span], weights=w[span], axis=0)


def transitions(v, src, weights, left, right):
    """Compare signed dB changes with the same transition in the source."""
    def delta(x, wt):
        return db(avg(x, wt, right))-db(avg(x, wt, left))
    ref = delta(src, weights)
    mix = delta(v['mix'], v['duration'])
    # A release into silence or a matching source crescendo isn't a gain fault.
    if min(db(avg(src, weights, s)) for s in (left, right)) < -48:
        return
    if (abs(mix) >= 3 and abs(mix)-np.sign(mix)*ref >= 2.5
            and min(db(avg(v['mix'], v['duration'], s)) for s in (left, right)) > -48):
        yield 'mix_step', abs(mix)-np.sign(mix)*ref, dict(mix_db=mix, source_db=ref)
    for j, name in enumerate(('lead', 'counter')):
        values = [v['attack'][s, j] for s in (left, right)]
        values = [a[np.isfinite(a)] for a in values]
        if any(len(a) < 3 or a.min() < -60 for a in values):
            continue
        change = np.median(values[1])-np.median(values[0])
        mean = values[1].mean()-values[0].mean()
        excess = abs(change)-np.sign(change)*ref
        if abs(change) >= 3 and np.sign(change)*mean >= 2.5 and excess >= 2.5:
            yield name+'_step', excess, dict(attack_db=change, mean_db=mean,
                                              mix_db=mix, source_db=ref)


def sustained(v, span):
    """A bright pulse must also reach the full mix. Ignore cymbal-only peaks."""
    def level(key):
        return db(avg(v[key], v['duration'], span).sum())
    share = level("upper")-level("voice")
    full = level("bright")-level("mix")
    fraction = np.mean(db(v['upper'][span].sum(1))-db(v['voice'][span].sum(1)) > -8)
    if share > -8 and full > -11 and fraction >= .6 and level("voice") > -40:
        return dict(pulse_band_db=share, mix_band_db=full, fraction=fraction)


def context(score, controls, start, end):
    """Show what changed around an audible step without deducing velocity from RMS."""
    part = score[start:end] & 127
    out = dict(drums=int(np.count_nonzero(part[:, 3])))
    if controls is not None:
        gain, style, expr = controls[start:end].T
        out["gain_range"] = [int(gain.min()), int(gain.max())]
    for j, name in enumerate(("lead", "counter")):
        code = part[:, j]
        hits = code > 1
        voice = dict(attacks=int(hits.sum()), soft=int((code >= 70).sum()))
        if controls is not None and hits.any():
            vol = 5 + ((expr >> 1) & 7) if j else 8 + (expr >> 5)
            duty = (style >> (4 if j else 6)) & 3
            voice.update(median_volume=float(np.median(vol[hits])),
                         duty=np.unique(duty[hits]).tolist())
        out[name] = voice
    return out


def carry(raw):
    i = np.maximum.accumulate(np.where(raw == 1, -1, np.arange(len(raw))))
    return np.where(i < 0, -1, raw[i])


def free_rows(notes, views, protected, claims):
    # A hold following a rest is quiet. A decayed or gated held note is occupied.
    free = carry(notes[:, 1]) == 0
    for v in views.values():
        free &= db(v['voice'][:, 1]) < -52
    for i, _ in protected:
        free[i] = False
    if claims is not None:
        free &= ~claims
    return free


def spans(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return zip(edges[::2], edges[1::2])


def support(x):
    return x / np.maximum(x.max(axis=1, keepdims=True), 1e-9)


def presence(x, normalized=False):
    """Compare pitch classes at both octaves allowing one row of timing error."""
    a = x if normalized else support(x)
    classes = np.stack([a[:, k::12].max(1) for k in range(12)], axis=1)
    padded = np.pad(classes, ((1, 1), (0, 0)))
    return np.maximum.reduce([padded[k:k+len(x)] for k in range(3)])


def inspect_source(source, stem, rendered, notes, bass, free, times, views):
    t = times['normal']
    strong = np.minimum(support(source), support(stem))
    active = ((source.max(1) > max(.001, .35*np.median(source.max(1))))
              & (stem.max(1) > max(.0001, .35*np.median(stem.max(1)))))
    strong[~active] = 0
    # Conservative: a pitch class in either speed is already represented.
    heard = np.maximum.reduce([presence(x) for x in rendered.values()])
    absent = heard[:, np.arange(92) % 12] < .22
    main = strong.argmax(1)
    lead, counter = (carry(x) for x in notes.T)
    low = carry(bass & 127)
    # Do not count a bass octave or a third harmonic as a missing lead.
    bass_match = (low > 1) & np.isin((main-low-22) % 12, [0, 7])
    lost = (strong.max(1) >= .72) & absent[np.arange(len(t)-1), main] & ~bass_match
    written = ((lead > 1) & ((lead-main) % 12 == 0)) | (
        (counter > 1) & ((counter-main) % 12 == 0))
    candidates = []
    for i in range(len(lost)):
        j = np.searchsorted(t, t[i]+.65)
        if j >= len(t):
            break
        ratio = np.average(lost[i:j], weights=np.diff(t[i:j+1]))
        if ratio >= .6:
            candidates.append((ratio, i, j))
    for ratio, i, j in nonoverlap(candidates):
        yield event('melody_review', i, j, times, uncovered_fraction=ratio,
                    written_fraction=written[i:j][lost[i:j]].mean())
    # Only flag a potential second voice if the recorded lead is present.
    sounding = np.logical_and.reduce([db(v["voice"][:, 0]) > -48 for v in views.values()])
    lead_support = presence(strong, normalized=True)[np.arange(len(lead)), lead % 12]
    for p in np.flatnonzero((strong >= .48).any(axis=0)):
        interval = (lead-p) % 12
        ok = (free & sounding & (lead > 1) & (strong[:, p] >= .48) & absent[:, p]
              & ~np.isin(interval, [0, 1, 2, 10, 11]) & (lead+19 != p)
              & ((low <= 1) | ~np.isin((p-low-22) % 12, [0, 7])))
        for i, j in spans(ok):
            if j-i >= 3 and min(c[j]-c[i] for c in times.values()) >= .14:
                # A strong original part could be the lead itself.
                if np.mean(lead_support[i:j] >= .25) >= .6:
                    yield event('counter_review', i, j, times, support=strong[i:j, p].mean())



def nonoverlap(candidates):
    used = set()
    for item in sorted(candidates, key=lambda x: -x[0]):
        _, i, j = item[:3]
        if not used.intersection(range(i, j)):
            used.update(range(i, j))
            yield item

def scan(entry, traces=None):
    score = np.load(entry['score'], allow_pickle=False)
    notes = pitches(score)
    gaps = entry.get('counter_gaps', [])
    check_gaps(score, gaps)
    clocks, views, rendered = {}, {}, {}
    for name, version in entry['versions'].items():
        with open(version['frames']) as f:
            t = clocks[name] = row_times(f, len(score))
        views[name] = capture(version, t, notes)
        rendered[name] = peaks(version['pulses'], (t[:-1]+t[1:])/2)
    if 'normal' not in clocks:
        raise ValueError("missing normal reference clock")
    t = clocks['normal']
    offset = entry.get('offset', 0.)
    x, rate = mono(entry['take'])
    end = np.searchsorted(t+offset, len(x)/rate, side='right')-1
    if not np.isfinite(offset) or offset < 0 or end < 2 or t[-1]-t[end] > 1.5:
        raise ValueError("check source duration and offset")
    src, high = bands(x, rate, t[:end+1]+offset)
    source = peaks(entry['take'], (t[:-1]+t[1:])/2+offset)
    source[end:] = 0
    stem = np.load(entry['stem'], allow_pickle=False)
    if (stem.ndim != 2 or len(stem) != len(score) or stem.shape[1] < 92
            or not np.isfinite(stem).all() or stem.min() < 0):
        raise ValueError("need aligned melodic strengths per score row")
    stem = stem[:, :92].copy()
    stem[:, :54] = 0
    if not stem.any() or not source.any():
        raise ValueError("no usable melodic evidence")
    stats, claims, controls = {}, None, None
    if traces:
        stats, claims, controls = combat(traces, entry['slug'], clocks, score)
    free = free_rows(notes, views, gaps, claims)
    flags = list(inspect_source(source, stem, rendered, notes, score[:, 2],
                                free, clocks, views))
    weights = np.diff(t)
    for name, v in views.items():
        groups = {}
        for i in range(end):
            a, b = np.searchsorted(t, [t[i]-.8, t[i]+.8])
            if b > end:
                break
            if t[i]-t[a] > .68:
                for kind, priority, values in transitions(v, src, weights, slice(a, i), slice(i, b)):
                    item = event(kind, a, b, clocks, pivot=i, **values)
                    groups.setdefault(kind, []).append((priority, a, b, item))
            span = slice(i, b)
            bright = sustained(v, span)
            if bright:
                reference = db(avg(high, weights, span))-db(avg(src, weights, span))
                item = event("brightness", i, b, clocks, source_band_db=reference, **bright)
                groups.setdefault("brightness", []).append((bright["pulse_band_db"], i, b, item))
        for candidates in groups.values():
            for _, a, b, item in nonoverlap(candidates):
                if "pivot" in item:
                    i = item["pivot"] = int(item["pivot"])
                    item.update(before=context(score, controls, a, i),
                                after=context(score, controls, i, b))
                flags.append(dict(version=name, **item))
    return dict(rows=len(score), compared_rows=int(end), speeds=list(sorted(views)),
                combat=stats, free_rows=int(free.sum()), flags=flags)


def compare(report, baseline):
    if report.keys() != baseline.keys():
        raise ValueError("track list changed")
    failed = False
    for slug, song in report.items():
        prev = baseline[slug]
        if (any(song[k] != prev[k] for k in ("rows", "speeds", "compared_rows"))
                or song["combat"].keys() != prev["combat"].keys()):
            raise ValueError(f"{slug}: coverage changed")
        def key(f):
            return f["kind"], f.get("version"), tuple(f["rows"]), f.get("pivot")
        seen = {key(f): f for f in prev["flags"]}
        def review(f):
            prior = seen.get(key(f))
            if prior is None:
                return True
            if f["kind"].endswith("_step"):
                k = "attack_db" if "attack_db" in f else "mix_db"
                return abs(f[k]-prior[k]) >= 1.5
            if f["kind"] == "brightness":
                return f["pulse_band_db"]-prior["pulse_band_db"] >= 1.5
            return f.get("uncovered_fraction", 0)-prior.get("uncovered_fraction", 0) >= .15
        song["new"] = [f for f in song["flags"] if review(f)]
        failed |= bool(song["new"])
        for name, result in song["combat"].items():
            for ch in ("ch1", "ch4"):
                old = prev["combat"][name][ch]
                record = result[ch]
                if old["planned"] != record["planned"]:
                    raise ValueError(f"{slug}: {ch} attack count changed, review score")
                record["added_losses"] = sorted(set(record["skipped"])-set(old["skipped"]))
                record["recovered"] = sorted(set(old["skipped"])-set(record["skipped"]))
                failed |= bool(record["added_losses"])
    return failed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--traces", type=Path)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--fail-on-new", action="store_true")
    args = p.parse_args()
    if args.fail_on_new and not args.baseline:
        p.error("--fail-on-new requires --baseline")
    report = {}
    for entry in json.loads(args.manifest.read_text()):
        if entry["slug"] in report:
            p.error("duplicate slug")
        report[entry['slug']] = scan(entry, args.traces)
    if not report:
        p.error("empty manifest")
    builds = {(v['rom'], v['experiment']) for s in report.values() for v in s['combat'].values()}
    if len(builds) > 1:
        p.error("different builds across tracks")
    failed = args.baseline and compare(report, json.loads(args.baseline.read_text()))
    print(json.dumps(report, allow_nan=False, indent=2))
    if args.fail_on_new and failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
