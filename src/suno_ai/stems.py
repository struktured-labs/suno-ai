"""Stem separation for Suno tracks — see what's in the mix before layering."""

from __future__ import annotations

import subprocess
from pathlib import Path


def separate_stems(audio_path: str, output_dir: str | None = None, model: str = "htdemucs") -> dict[str, Path]:
    """Separate a track into drums/bass/vocals/other stems using Demucs.

    Args:
        audio_path: Path to input audio file
        output_dir: Where to save stems (default: same dir as input, in stems/ subfolder)
        model: Demucs model name (htdemucs is default, best quality)

    Returns:
        Dict mapping stem name to file path
    """
    src = Path(audio_path)
    if output_dir is None:
        output_dir = str(src.parent / "stems")
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    print(f"Separating {src.name}...")
    result = subprocess.run(
        [
            "uv", "run", "--project", "/home/struktured/projects/suno-ai",
            "python", "-m", "demucs.separate",
            "-n", model,
            "-o", str(out),
            str(src),
        ],
        capture_output=True, text=True, timeout=300,
    )
    if result.returncode != 0:
        print(result.stderr[-500:])
        raise RuntimeError("Demucs separation failed")

    # Demucs saves to {output_dir}/{model}/{track_name}/{stem}.wav
    stem_dir = out / model / src.stem
    stems = {}
    for stem in ("drums", "bass", "vocals", "other"):
        stem_path = stem_dir / f"{stem}.wav"
        if stem_path.exists():
            stems[stem] = stem_path
    return stems
