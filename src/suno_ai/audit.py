"""Audio auditing — analyze generated tracks and rank by quality signals.

Runs ffprobe-based analysis on each track to flag issues and score quality.
No ML deps — pure signal analysis via ffmpeg/ffprobe.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class AuditResult:
    """Quality audit for a single track."""

    track_id: str
    file: Path
    duration: float = 0.0
    sample_rate: int = 0
    bit_depth: int = 0
    channels: int = 0
    peak_db: float = -100.0
    mean_db: float = -100.0
    silence_ratio: float = 0.0  # fraction of track that's silence
    clipping: bool = False
    score: float = 0.0  # 0-100 composite quality score
    issues: list[str] = field(default_factory=list)
    verdict: str = ""  # "keep", "maybe", "skip"

    @property
    def summary(self) -> str:
        stars = "★" * max(1, round(self.score / 20)) + "☆" * (5 - max(1, round(self.score / 20)))
        return (
            f"{self.verdict.upper():6s} {stars} {self.score:5.1f}  "
            f"{self.duration:5.1f}s  peak={self.peak_db:+.1f}dB  "
            f"silence={self.silence_ratio:.0%}  {self.track_id}"
        )


def probe_stream_info(path: Path) -> dict:
    """Extract stream info via ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "quiet", "-print_format", "json",
                "-show_streams", "-show_format", str(path),
            ],
            capture_output=True, text=True, timeout=30,
        )
        return json.loads(result.stdout)
    except Exception:
        return {}


def measure_loudness(path: Path) -> dict:
    """Measure loudness stats via ffmpeg volumedetect + astats."""
    stats = {}

    # volumedetect for peak/mean
    result = subprocess.run(
        [
            "ffmpeg", "-i", str(path),
            "-af", "volumedetect",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, timeout=60,
    )
    import re
    for line in result.stderr.split("\n"):
        if "max_volume" in line:
            m = re.search(r"max_volume:\s*([-\d.]+)", line)
            if m:
                stats["peak_db"] = float(m.group(1))
        if "mean_volume" in line:
            m = re.search(r"mean_volume:\s*([-\d.]+)", line)
            if m:
                stats["mean_db"] = float(m.group(1))

    # silencedetect for silence ratio
    result = subprocess.run(
        [
            "ffmpeg", "-i", str(path),
            "-af", "silencedetect=noise=-40dB:d=1",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, timeout=60,
    )
    silence_total = 0.0
    for line in result.stderr.split("\n"):
        if "silence_duration" in line:
            m = re.search(r"silence_duration:\s*([\d.]+)", line)
            if m:
                silence_total += float(m.group(1))
    stats["silence_total"] = silence_total

    return stats


def audit_track(track_id: str, path: Path) -> AuditResult:
    """Run full quality audit on a single track file."""
    result = AuditResult(track_id=track_id, file=path)

    if not path.exists():
        result.issues.append("file not found")
        result.verdict = "skip"
        return result

    # Stream info
    info = probe_stream_info(path)
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "audio":
            result.duration = float(stream.get("duration", 0))
            result.sample_rate = int(stream.get("sample_rate", 0))
            result.channels = int(stream.get("channels", 0))
            bits = stream.get("bits_per_raw_sample") or stream.get("bits_per_sample")
            if bits:
                result.bit_depth = int(bits)
            break

    if result.duration == 0:
        fmt = info.get("format", {})
        result.duration = float(fmt.get("duration", 0))

    # Loudness
    loudness = measure_loudness(path)
    result.peak_db = loudness.get("peak_db", -100.0)
    result.mean_db = loudness.get("mean_db", -100.0)
    silence_total = loudness.get("silence_total", 0.0)
    result.silence_ratio = silence_total / result.duration if result.duration > 0 else 0.0
    result.clipping = result.peak_db >= -0.1

    # Score
    score = 100.0
    issues = []

    # Duration checks
    if result.duration < 30:
        score -= 30
        issues.append(f"very short ({result.duration:.0f}s)")
    elif result.duration < 60:
        score -= 10
        issues.append(f"short ({result.duration:.0f}s)")

    # Silence check
    if result.silence_ratio > 0.3:
        score -= 25
        issues.append(f"high silence ({result.silence_ratio:.0%})")
    elif result.silence_ratio > 0.15:
        score -= 10
        issues.append(f"moderate silence ({result.silence_ratio:.0%})")

    # Clipping
    if result.clipping:
        score -= 15
        issues.append("clipping detected")

    # Too quiet
    if result.mean_db < -30:
        score -= 20
        issues.append(f"very quiet (mean {result.mean_db:.1f}dB)")
    elif result.mean_db < -24:
        score -= 5
        issues.append(f"quiet (mean {result.mean_db:.1f}dB)")

    # Dynamic range (peak vs mean) — too compressed or too dynamic
    dynamic_range = result.peak_db - result.mean_db
    if dynamic_range < 3:
        score -= 10
        issues.append(f"over-compressed (DR {dynamic_range:.1f}dB)")
    elif dynamic_range > 25:
        score -= 5
        issues.append(f"very dynamic (DR {dynamic_range:.1f}dB)")

    result.score = max(0, min(100, score))
    result.issues = issues

    # Verdict
    if result.score >= 70:
        result.verdict = "keep"
    elif result.score >= 45:
        result.verdict = "maybe"
    else:
        result.verdict = "skip"

    return result


def audit_batch(tracks: dict[str, Path]) -> list[AuditResult]:
    """Audit multiple tracks and return sorted by score (best first)."""
    results = []
    for track_id, path in tracks.items():
        print(f"  Auditing {track_id}...")
        results.append(audit_track(track_id, path))
    results.sort(key=lambda r: r.score, reverse=True)
    return results


def print_audit_report(results: list[AuditResult]) -> None:
    """Print a formatted audit report."""
    print(f"\n{'=' * 72}")
    print(f"  AUDIT REPORT — {len(results)} tracks")
    print(f"{'=' * 72}\n")

    keeps = [r for r in results if r.verdict == "keep"]
    maybes = [r for r in results if r.verdict == "maybe"]
    skips = [r for r in results if r.verdict == "skip"]

    if keeps:
        print(f"  KEEP ({len(keeps)}):")
        for r in keeps:
            print(f"    {r.summary}")
            if r.issues:
                print(f"      issues: {', '.join(r.issues)}")

    if maybes:
        print(f"\n  MAYBE ({len(maybes)}):")
        for r in maybes:
            print(f"    {r.summary}")
            if r.issues:
                print(f"      issues: {', '.join(r.issues)}")

    if skips:
        print(f"\n  SKIP ({len(skips)}):")
        for r in skips:
            print(f"    {r.summary}")
            if r.issues:
                print(f"      issues: {', '.join(r.issues)}")

    print(f"\n{'=' * 72}")
    print(f"  Best: {keeps[0].track_id} ({keeps[0].score:.0f}/100)" if keeps else "  No tracks passed audit.")
    print(f"{'=' * 72}\n")
