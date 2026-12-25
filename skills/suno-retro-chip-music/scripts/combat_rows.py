"""Match actual Quintra CH1 and drum dispatches to one complete score loop."""
import json

import numpy as np


def validate(trace, score):
    rows = trace["rows"]
    n = len(score)
    if len(rows) != n:
        raise ValueError("incomplete combat loop")
    idx = np.array([r["row"] for r in rows])
    if not np.issubdtype(idx.dtype, np.integer) or not np.array_equal(
            idx, (np.arange(n) + idx[0]) % n):
        raise ValueError("nonconsecutive combat rows")
    if np.any(np.diff([r["frame"] for r in rows]) < 0):
        raise ValueError("nonmonotonic combat frames")
    if not np.array_equal(score[idx], [r["score"] for r in rows]):
        raise ValueError("trace does not match score bytes")
    order = np.argsort(idx)
    busy = np.zeros((n, 2), bool)
    counts = {}
    for j, (ch, col) in enumerate(((1, 1), (4, 3))):
        timers = [r[f'busy{ch}'] for r in rows]
        hits = [r[f'hit{ch}'] for r in rows]
        if (any(type(v) is not int or not 0 <= v <= 255 for v in timers)
                or any(type(v) is not bool for v in hits)):
            raise ValueError("invalid timer or dispatch")
        busy[:, j] = np.array(timers)[order] > 0
        planned = (score[:, col] & 127) > int(ch == 1)
        if not np.array_equal(planned & ~busy[:, j], np.array(hits)[order]):
            raise ValueError(f"CH{ch} arbitration mismatch, check ROM, symbols and hooks")
        counts[f"ch{ch}"] = dict(planned=int(planned.sum()),
                                 skipped=np.flatnonzero(planned & busy[:, j]).tolist())
    return counts, busy[:, 0]


def combat(directory, slug, versions, score):
    claims = np.zeros(len(score), bool)
    results = {}
    controls = None
    for mode in versions:
        for action in ("idle", "fire"):
            key = f"{mode}-{action}"
            trace = json.loads((directory / f"{slug}-{key}.json").read_text())
            if (trace["slug"], trace["mode"], trace["action"]) != (slug, mode, action):
                raise ValueError("wrong combat condition")
            counts, busy = validate(trace, score)
            current = np.array([[r["gain"], r["style"], r["expr"]]
                                for r in sorted(trace["rows"], key=lambda r: r["row"])])
            if (not np.issubdtype(current.dtype, np.integer) or current.min() < 0
                    or current.max() > 255 or current[:, 0].max() > 15
                    or (controls is not None and not np.array_equal(controls, current))):
                raise ValueError("invalid or inconsistent playback controls")
            controls = current
            claims |= busy
            results[key] = dict(rom=trace["rom"], experiment=trace.get("experiment"), **counts)
    if len({(v["rom"], v["experiment"]) for v in results.values()}) != 1:
        raise ValueError("mixed combat builds")
    return results, claims, controls
