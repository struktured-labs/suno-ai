"""Audio post-processing — normalize, trim, fade, effects via ffmpeg."""

from __future__ import annotations

import subprocess
from pathlib import Path


def normalize(src: Path, dest: Path | None = None, target_lufs: float = -14.0) -> Path:
    """Loudness-normalize audio to target LUFS (EBU R128)."""
    dest = dest or src.with_stem(src.stem + "_norm")

    # Two-pass loudness normalization
    # Pass 1: measure
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src),
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:print_format=json",
            "-f", "null", "-",
        ],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg loudnorm measure failed: {result.stderr[-300:]}")

    # Extract measured values from stderr JSON
    import json
    import re

    json_match = re.search(r"\{[^}]*input_i[^}]*\}", result.stderr, re.DOTALL)
    if not json_match:
        raise RuntimeError("Could not parse loudnorm measurements")

    stats = json.loads(json_match.group())

    # Pass 2: apply
    af = (
        f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:"
        f"measured_I={stats['input_i']}:"
        f"measured_LRA={stats['input_lra']}:"
        f"measured_TP={stats['input_tp']}:"
        f"measured_thresh={stats['input_thresh']}:"
        f"offset={stats['target_offset']}:linear=true"
    )
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-af", af, str(dest)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg loudnorm apply failed: {result.stderr[-300:]}")

    print(f"Normalized: {dest} (target {target_lufs} LUFS)")
    return dest


def trim(src: Path, start: float, end: float, dest: Path | None = None) -> Path:
    """Trim audio to [start, end] seconds."""
    dest = dest or src.with_stem(src.stem + "_trim")
    duration = end - start
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src),
            "-ss", str(start), "-t", str(duration),
            "-c", "copy", str(dest),
        ],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Trim failed: {result.stderr[-300:]}")
    print(f"Trimmed: {dest} ({start:.1f}s - {end:.1f}s)")
    return dest


def fade(
    src: Path,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    dest: Path | None = None,
) -> Path:
    """Apply fade in/out."""
    dest = dest or src.with_stem(src.stem + "_fade")
    filters = []
    if fade_in > 0:
        filters.append(f"afade=t=in:st=0:d={fade_in}")
    if fade_out > 0:
        # Need to know duration for fade out
        from .browser import probe_duration
        dur = probe_duration(src)
        if dur > 0:
            filters.append(f"afade=t=out:st={dur - fade_out}:d={fade_out}")

    if not filters:
        raise ValueError("Specify at least fade_in or fade_out > 0")

    af = ",".join(filters)
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-af", af, str(dest)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Fade failed: {result.stderr[-300:]}")
    print(f"Faded: {dest} (in={fade_in}s, out={fade_out}s)")
    return dest


def convert(src: Path, fmt: str, dest: Path | None = None) -> Path:
    """Convert audio format."""
    dest = dest or src.with_suffix(f".{fmt}")
    from .browser import convert_audio
    convert_audio(src, dest, fmt=fmt)
    return dest


def concatenate(files: list[Path], dest: Path, crossfade: float = 0.0) -> Path:
    """Concatenate multiple audio files, optionally with crossfade."""
    if crossfade > 0 and len(files) > 1:
        # Build acrossfade filter chain
        inputs = " ".join(f"-i {f}" for f in files)
        filter_parts = []
        for i in range(len(files) - 1):
            a = f"[{i}]" if i == 0 else f"[a{i}]"
            b = f"[{i + 1}]"
            out = f"[a{i + 1}]"
            filter_parts.append(f"{a}{b}acrossfade=d={crossfade}:c1=tri:c2=tri{out}")
        af = ";".join(filter_parts)
        final_label = f"[a{len(files) - 1}]"
        cmd = f"ffmpeg -y {inputs} -filter_complex \"{af}\" -map \"{final_label}\" {dest}"
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    else:
        # Simple concat
        list_file = dest.with_suffix(".txt")
        list_file.write_text("\n".join(f"file '{f}'" for f in files))
        result = subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0",
             "-i", str(list_file), "-c", "copy", str(dest)],
            capture_output=True, text=True,
        )
        list_file.unlink(missing_ok=True)

    if result.returncode != 0:
        raise RuntimeError(f"Concat failed: {result.stderr[-300:]}")
    print(f"Concatenated {len(files)} files: {dest}")
    return dest
