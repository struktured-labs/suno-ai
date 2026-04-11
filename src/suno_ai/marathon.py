"""Marathon generation — run all day with slight prompt variations."""

from __future__ import annotations

import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(line_buffering=True)

from .browser import (
    close_session,
    generate_track,
    open_session,
    human_delay,
    PROJECT_ROOT,
)
from .manifest import Manifest

# Base prompt that produced the v15 bangers
BASE_STYLE = "dubstep, 135 BPM, halftime, chromatic bass slides, bass pitch hook, smooth sub bass, high low contrast, swampy, minimal female whisper, no singing, mostly instrumental, not try-hard, confident groove, effortless variation, dub bass, simple satisfying drops"

BASE_LYRICS = """[Instrumental intro - just a deep bass note]
(whisper) Wonk.

[Instrumental - groove settles but too safe, too simple]
(whisper) Not enough wonk.

[Instrumental - chromatic bass slides creep in, getting interesting]
(whisper) Wonk.

[Instrumental - bass goes haywire, pitch everywhere, drums chaotic, total overload]
(whisper) Too much wonk!

[Instrumental - everything snaps to one perfect locked groove, deep and satisfying]
(whisper) Wonk.

[Instrumental - groove rides, confident, just right amount of weirdness]
(whisper) Just right.

[Instrumental outro]
(whisper) Wonk calibrated."""

# Slight variations to sprinkle in
STYLE_TWEAKS = [
    "",  # pure v15
    ", extra bass weight",
    ", nastier wobble",
    ", deeper sub, darker",
    ", crunchier drums",
    ", more chromatic slides",
    ", vinyl crackle texture",
    ", industrial percussion accent",
    ", grimier bass tone",
    ", snappier snares",
    ", phaser on bass",
    ", tape saturation",
    ", lo-fi grit",
    ", thicker bass, wider stereo",
    ", more aggressive pitch bends",
    ", tighter groove, less reverb",
    ", moodier pads underneath",
    ", rattling hi-hats",
    ", more dramatic drops",
    ", subtle acid bass undertone",
]


def run_marathon(
    stop_hour: int = 18,  # 6 PM
    interval_min: int = 15,
    max_tracks: int = 100,
    max_consecutive_fails: int = 5,
):
    """Generate tracks every interval_min minutes until stop conditions."""
    stop_time = datetime.now().replace(hour=stop_hour, minute=0, second=0)
    if datetime.now() >= stop_time:
        stop_time += timedelta(days=1)

    print(f"{'=' * 60}")
    print(f"  MARATHON MODE")
    print(f"  Generating every {interval_min} min until {stop_time.strftime('%H:%M')}")
    print(f"  Max tracks: {max_tracks}")
    print(f"{'=' * 60}\n")

    pw, ctx, page, audio_urls, armed = open_session()
    generated = 0
    consecutive_fails = 0

    try:
        while datetime.now() < stop_time and generated < max_tracks:
            seq = generated + 1
            track_id = f"wonk-marathon-{seq:03d}"

            # Pick a random style tweak
            tweak = random.choice(STYLE_TWEAKS)
            style = BASE_STYLE + tweak
            if tweak:
                print(f"\n[{seq}] Tweak: {tweak.strip(', ')}")
            else:
                print(f"\n[{seq}] Pure v15 prompt")

            print(f"  Time: {datetime.now().strftime('%H:%M')} | "
                  f"Stop: {stop_time.strftime('%H:%M')} | "
                  f"Generated: {generated}")

            tweak_label = tweak.strip(", ") if tweak else "pure"
            entry = generate_track(
                page, audio_urls,
                track_id=track_id,
                title=f"Wonk Calibrated - {tweak_label}",
                style=style,
                lyrics=BASE_LYRICS,
                instrumental=False,
                timeout_sec=300,
                output_format="flac",
                source_idea=f"marathon gen #{seq}{tweak}",
                interceptor_armed=armed,
            )

            if entry:
                generated += 1
                consecutive_fails = 0
                print(f"  ✓ {track_id}: {entry.duration:.0f}s")

                # Copy 2+ min tracks to Music folder automatically
                if entry.duration >= 120:
                    import shutil
                    src = PROJECT_ROOT / entry.file
                    dst = Path.home() / "Music" / f"Wonk Calibrated (Marathon {seq}).flac"
                    shutil.copy2(str(src), str(dst))
                    print(f"  ★ 2+ min! Copied to ~/Music/")
            else:
                consecutive_fails += 1
                print(f"  ✗ Failed ({consecutive_fails}/{max_consecutive_fails})")

                if consecutive_fails >= max_consecutive_fails:
                    print(f"\n{max_consecutive_fails} consecutive fails — captcha lockout likely. Stopping.")
                    break

            # Wait for next generation
            remaining = stop_time - datetime.now()
            if remaining.total_seconds() <= 0:
                break

            wait = interval_min * 60
            jitter = random.uniform(-60, 60)  # +/- 1 min jitter
            wait = max(60, wait + jitter)

            print(f"  Next gen in {wait/60:.1f} min...")
            time.sleep(wait)

    finally:
        close_session(pw, ctx)

    # Final summary
    manifest = Manifest.load()
    marathon_tracks = {k: v for k, v in manifest.tracks.items() if k.startswith("wonk-marathon-")}
    long_tracks = {k: v for k, v in marathon_tracks.items() if v.duration >= 120}

    print(f"\n{'=' * 60}")
    print(f"  MARATHON COMPLETE")
    print(f"  Generated: {len(marathon_tracks)}")
    print(f"  2+ min bangers: {len(long_tracks)}")
    if long_tracks:
        print(f"  Best long tracks:")
        for tid, t in sorted(long_tracks.items(), key=lambda x: x[1].duration, reverse=True):
            print(f"    {tid}: {t.duration:.0f}s")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    run_marathon()
