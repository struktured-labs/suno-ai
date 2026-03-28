"""CLI for the Struktured Labs music pipeline."""

from __future__ import annotations

import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from .manifest import MANIFEST_PATH, Manifest, TrackEntry

console = Console()


@click.group()
def cli():
    """Struktured Labs music pipeline — Suno AI generation + post-processing."""
    pass


# ---------------------------------------------------------------------------
# Generate
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("track_id")
@click.option("--title", "-t", required=True, help="Song title")
@click.option("--style", "-s", required=True, help="Style/genre tags for Suno")
@click.option("--lyrics", "-l", default="", help="Lyrics (leave empty for instrumental)")
@click.option("--instrumental/--no-instrumental", default=True)
@click.option("--idea", "-i", default="", help="Original idea/concept (saved to manifest)")
@click.option("--timeout", default=300, help="Max seconds to wait for generation")
@click.option("--format", "output_format", default="flac", type=click.Choice(["flac", "wav", "ogg", "mp3"]))
@click.option("--preview", is_flag=True, help="Play result with mpv")
def generate(track_id, title, style, lyrics, instrumental, idea, timeout, output_format, preview):
    """Generate a track via Suno browser automation."""
    from .browser import close_session, generate_track, open_session

    pw, ctx, page, audio_urls = open_session()
    try:
        entry = generate_track(
            page, audio_urls,
            track_id=track_id,
            title=title,
            style=style,
            lyrics=lyrics,
            instrumental=instrumental,
            timeout_sec=timeout,
            output_format=output_format,
            source_idea=idea,
        )
        if entry:
            console.print(f"\n[green]Generated:[/green] {entry.title} → {entry.file}")
            if preview:
                import subprocess
                subprocess.run(["mpv", "--no-video", str(Path(entry.file))])
        else:
            console.print("[red]Generation timed out.[/red]")
            sys.exit(1)
    finally:
        close_session(pw, ctx)


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------


@cli.command()
def login():
    """Open browser for Suno login — saves session cookies."""
    from .browser import (
        ensure_logged_in,
        launch_browser,
        inject_cookies,
        save_session_cookies,
        close_session,
    )

    pw, ctx = launch_browser()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    inject_cookies(ctx)
    ensure_logged_in(page)
    save_session_cookies(ctx)
    console.print("[green]Login complete. Session cached.[/green]")
    close_session(pw, ctx)


# ---------------------------------------------------------------------------
# List tracks
# ---------------------------------------------------------------------------


@cli.command("list")
@click.option("--status", "-s", help="Filter by status")
@click.option("--tag", "-t", help="Filter by tag")
@click.option("--min-rating", "-r", type=int, help="Minimum rating (1-5)")
def list_tracks(status, tag, min_rating):
    """List all tracks in the manifest."""
    manifest = Manifest.load()
    tracks = manifest.list_tracks(status=status, tag=tag, min_rating=min_rating)

    if not tracks:
        console.print("[dim]No tracks found.[/dim]")
        return

    table = Table(title="Tracks")
    table.add_column("ID", style="cyan")
    table.add_column("Title", style="bold")
    table.add_column("Style", max_width=30)
    table.add_column("Duration", justify="right")
    table.add_column("Rating", justify="center")
    table.add_column("Status", style="green")
    table.add_column("Date")

    for tid, track in tracks.items():
        dur = f"{track.duration:.0f}s" if track.duration else "-"
        rating = f"{'★' * track.rating}{'☆' * (5 - track.rating)}" if track.rating else "-"
        table.add_row(tid, track.title, track.style[:30], dur, rating, track.status, track.generated_at)

    console.print(table)


# ---------------------------------------------------------------------------
# Rate / tag / annotate
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("track_id")
@click.option("--rating", "-r", type=click.IntRange(1, 5), help="Rating 1-5")
@click.option("--tag", "-t", multiple=True, help="Add tags")
@click.option("--note", "-n", help="Add a note")
@click.option("--status", "-s", type=click.Choice(["generated", "reviewed", "post_processed", "uploaded"]))
def tag(track_id, rating, tag, note, status):
    """Rate, tag, or annotate a track."""
    manifest = Manifest.load()
    if track_id not in manifest.tracks:
        console.print(f"[red]Track '{track_id}' not found.[/red]")
        sys.exit(1)

    track = manifest.tracks[track_id]
    if rating is not None:
        track.rating = rating
    if tag:
        track.tags = list(set(track.tags + list(tag)))
    if note:
        track.notes = note
    if status:
        track.status = status

    manifest.save_atomic()
    console.print(f"[green]Updated {track_id}[/green]")


# ---------------------------------------------------------------------------
# Post-process
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("track_id")
@click.option("--normalize/--no-normalize", default=True, help="Loudness normalize (EBU R128)")
@click.option("--target-lufs", default=-14.0, help="Target LUFS for normalization")
@click.option("--fade-in", default=0.0, help="Fade in duration (seconds)")
@click.option("--fade-out", default=0.0, help="Fade out duration (seconds)")
@click.option("--trim-start", default=0.0, help="Trim start (seconds)")
@click.option("--trim-end", default=0.0, help="Trim end (seconds, 0=no trim)")
@click.option("--format", "output_format", default="flac", type=click.Choice(["flac", "wav", "ogg", "mp3"]))
def postprocess(track_id, normalize, target_lufs, fade_in, fade_out, trim_start, trim_end, output_format):
    """Post-process a track (normalize, trim, fade)."""
    from .manifest import PROJECT_ROOT
    from . import postprocess as pp

    manifest = Manifest.load()
    if track_id not in manifest.tracks:
        console.print(f"[red]Track '{track_id}' not found.[/red]")
        sys.exit(1)

    track = manifest.tracks[track_id]
    src = PROJECT_ROOT / track.file
    if not src.exists():
        console.print(f"[red]File not found: {src}[/red]")
        sys.exit(1)

    current = src

    if trim_end > 0:
        current = pp.trim(current, trim_start, trim_end)

    if fade_in > 0 or fade_out > 0:
        current = pp.fade(current, fade_in=fade_in, fade_out=fade_out)

    if normalize:
        current = pp.normalize(current, target_lufs=target_lufs)

    if output_format != current.suffix.lstrip("."):
        current = pp.convert(current, output_format)

    # Update manifest
    track.file = str(current.relative_to(PROJECT_ROOT))
    track.status = "post_processed"
    manifest.save_atomic()
    console.print(f"[green]Post-processed: {current}[/green]")


# ---------------------------------------------------------------------------
# Play
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("track_id")
def play(track_id):
    """Play a track with mpv."""
    import subprocess

    from .manifest import PROJECT_ROOT

    manifest = Manifest.load()
    if track_id not in manifest.tracks:
        console.print(f"[red]Track '{track_id}' not found.[/red]")
        sys.exit(1)

    track = manifest.tracks[track_id]
    path = PROJECT_ROOT / track.file
    if not path.exists():
        console.print(f"[red]File not found: {path}[/red]")
        sys.exit(1)

    console.print(f"[bold]{track.title}[/bold] — {track.style}")
    subprocess.run(["mpv", "--no-video", str(path)])


# ---------------------------------------------------------------------------
# Explore (DOM debug)
# ---------------------------------------------------------------------------


@cli.command()
def explore():
    """Open Suno in browser for DOM exploration/debugging."""
    from .browser import (
        enable_advanced_mode,
        ensure_logged_in,
        inject_cookies,
        launch_browser,
        close_session,
    )

    pw, ctx = launch_browser()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    inject_cookies(ctx)
    ensure_logged_in(page)

    console.print("\n[bold]DOM Exploration[/bold]\n")
    page.wait_for_timeout(2000)

    console.print("[cyan]Textareas:[/cyan]")
    for i in range(page.locator("textarea").count()):
        ta = page.locator("textarea").nth(i)
        console.print(f"  [{i}] placeholder={ta.get_attribute('placeholder')!r}")

    console.print("\n[cyan]Text Inputs:[/cyan]")
    for i in range(page.locator("input[type='text'], input:not([type])").count()):
        inp = page.locator("input[type='text'], input:not([type])").nth(i)
        console.print(f"  [{i}] placeholder={inp.get_attribute('placeholder')!r}")

    console.print("\n[cyan]Buttons:[/cyan]")
    for i in range(min(page.locator("button").count(), 20)):
        btn = page.locator("button").nth(i)
        text = btn.inner_text()[:50] if btn.is_visible() else "(hidden)"
        console.print(f"  [{i}] text={text!r}")

    console.print("\nPress Ctrl+C to close.")
    try:
        import time
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        close_session(pw, ctx)


if __name__ == "__main__":
    cli()
