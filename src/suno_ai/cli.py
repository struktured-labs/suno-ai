"""CLI for the Struktured Labs music pipeline."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from .manifest import MANIFEST_PATH, PROJECT_ROOT, Manifest, TrackEntry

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

    pw, ctx, page, audio_urls, armed = open_session()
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
            interceptor_armed=armed,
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
# Batch generate + audit
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("base_id")
@click.option("--title", "-t", required=True, help="Song title (variants get numbered)")
@click.option("--style", "-s", required=True, help="Style/genre tags for Suno")
@click.option("--lyrics", "-l", default="", help="Lyrics (leave empty for instrumental)")
@click.option("--instrumental/--no-instrumental", default=True)
@click.option("--idea", "-i", default="", help="Original idea/concept")
@click.option("--count", "-n", default=10, help="Number of tracks to generate (Suno makes 2 per click)")
@click.option("--timeout", default=300, help="Max seconds to wait per generation round")
@click.option("--format", "output_format", default="flac", type=click.Choice(["flac", "wav", "ogg", "mp3"]))
@click.option("--parallel", "-p", default=1, help="Number of parallel browser tabs (careful with rate limits)")
@click.option("--keep-top", "-k", default=0, help="Auto-keep only top N tracks (0=keep all passing audit)")
def batch(base_id, title, style, lyrics, instrumental, idea, count, timeout, output_format, parallel, keep_top):
    """Generate N tracks with same prompt, audit them, present the best.

    Suno generates 2 songs per "Create" click. So --count 10 means 5 rounds.
    After all tracks are generated, runs an audio quality audit and ranks them.
    Only tracks scoring "keep" or "maybe" are presented.

    Example:
        suno batch chill-ambient --title "Drifting" --style "ambient, lo-fi" -n 10
    """
    from .audit import audit_batch, print_audit_report
    from .browser import (
        close_session,
        generate_track,
        open_session,
        setup_audio_interceptor,
    )

    rounds = (count + 1) // 2  # Suno makes 2 per click
    total_expected = rounds * 2
    console.print(
        f"[bold]Batch generating {total_expected} tracks "
        f"({rounds} rounds × 2 per click)[/bold]"
    )

    if parallel > 1:
        console.print(f"[yellow]Parallel mode: {parallel} tabs[/yellow]")
        _batch_parallel(
            base_id, title, style, lyrics, instrumental, idea,
            rounds, timeout, output_format, parallel, keep_top,
        )
        return

    # Sequential mode — one browser, one page
    pw, ctx, page, audio_urls, armed = open_session()
    generated: dict[str, Path] = {}

    try:
        for round_idx in range(rounds):
            # Each "Create" click makes 2 variants
            for variant in range(2):
                seq = round_idx * 2 + variant + 1
                track_id = f"{base_id}-{seq:02d}"
                variant_title = f"{title} (v{seq})"

                console.print(
                    f"\n[cyan][{seq}/{total_expected}][/cyan] "
                    f"Generating {track_id}..."
                )

                # Only click Create once per round (first variant)
                if variant == 0:
                    entry = generate_track(
                        page, audio_urls,
                        track_id=track_id,
                        title=variant_title,
                        style=style,
                        lyrics=lyrics,
                        instrumental=instrumental,
                        timeout_sec=timeout,
                        output_format=output_format,
                        source_idea=idea,
                        interceptor_armed=armed,
                    )
                else:
                    # Second track from same Create click — Suno can take 30-60s
                    # to drop the second clip URL. Poll the interceptor until a new
                    # URL appears or we time out.
                    from .browser import OUTPUT_DIR, download_audio, convert_audio, probe_duration
                    from .manifest import Manifest as M
                    from urllib.parse import urlparse

                    poll_deadline = time.time() + 90
                    new_urls: list[str] = []
                    known_urls = {t_entry.suno_url for t_entry in Manifest.load().tracks.values()}
                    while time.time() < poll_deadline:
                        new_urls = [u for u in audio_urls if u not in known_urls]
                        if new_urls:
                            break
                        time.sleep(2)
                    if new_urls:
                        url = new_urls[-1]
                        ext = Path(urlparse(url).path).suffix or ".mp3"
                        raw = OUTPUT_DIR / f"{track_id}{ext}"
                        final = OUTPUT_DIR / f"{track_id}.{output_format}"
                        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                        download_audio(url, raw)
                        if ext.lstrip(".") != output_format:
                            convert_audio(raw, final, fmt=output_format)
                            raw.unlink(missing_ok=True)
                        else:
                            final = raw
                        dur = probe_duration(final)
                        entry = TrackEntry(
                            file=str(final.relative_to(PROJECT_ROOT)),
                            title=variant_title,
                            style=style,
                            lyrics=lyrics,
                            instrumental=instrumental,
                            duration=round(dur, 2),
                            suno_url=url,
                            source_idea=idea,
                        )
                        manifest = Manifest.load()
                        manifest.upsert_track(track_id, entry)
                        manifest.save_atomic()
                        print(f"Track ready: {final}")
                    else:
                        entry = None
                        console.print(f"  [dim]No second track captured this round.[/dim]")

                if entry:
                    generated[track_id] = PROJECT_ROOT / entry.file
                    console.print(f"  [green]✓[/green] {track_id}: {entry.duration:.0f}s")
                else:
                    console.print(f"  [red]✗[/red] {track_id}: failed/timeout")

                # Human-like delay between generations to avoid captcha escalation
                if seq < total_expected:
                    import random as _rnd
                    delay = _rnd.uniform(5, 12)
                    console.print(f"  [dim]Cooling off {delay:.0f}s...[/dim]")
                    time.sleep(delay)

    finally:
        close_session(pw, ctx)

    _run_audit(generated, keep_top)


def _batch_parallel(
    base_id, title, style, lyrics, instrumental, idea,
    rounds, timeout, output_format, parallel, keep_top,
):
    """Run batch generation with multiple browser tabs in the same context."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .browser import (
        close_session,
        launch_browser,
        inject_cookies,
        ensure_logged_in,
        generate_track,
        setup_audio_interceptor,
        OUTPUT_DIR,
        download_audio,
        convert_audio,
        probe_duration,
    )
    import os

    pw, ctx = launch_browser()
    inject_cookies(ctx)
    clerk_client = os.environ.get("CLERK_CLIENT", "").strip()
    if clerk_client:
        ctx.add_cookies([{
            "name": "__client", "value": clerk_client,
            "domain": "auth.suno.com", "path": "/",
            "httpOnly": True, "secure": True, "sameSite": "None",
        }])

    # Login on first page
    first_page = ctx.pages[0] if ctx.pages else ctx.new_page()
    ensure_logged_in(first_page)
    first_page.close()

    generated: dict[str, Path] = {}

    def run_round(round_idx: int, tab_idx: int):
        """Generate one round (2 tracks) in a dedicated tab."""
        page = ctx.new_page()
        audio_urls: list[str] = []
        setup_audio_interceptor(page, audio_urls)

        seq = round_idx * 2 + 1
        track_id = f"{base_id}-{seq:02d}"
        variant_title = f"{title} (v{seq})"

        entry = generate_track(
            page, audio_urls,
            track_id=track_id,
            title=variant_title,
            style=style,
            lyrics=lyrics,
            instrumental=instrumental,
            timeout_sec=timeout,
            output_format=output_format,
            source_idea=idea,
        )

        results = []
        if entry:
            results.append((track_id, PROJECT_ROOT / entry.file))

        # Try to grab second track from same click
        from urllib.parse import urlparse
        time.sleep(5)
        manifest = Manifest.load()
        known_urls = {t.suno_url for t in manifest.tracks.values()}
        new_urls = [u for u in audio_urls if u not in known_urls]
        if new_urls:
            url = new_urls[-1]
            track_id_2 = f"{base_id}-{seq + 1:02d}"
            ext = Path(urlparse(url).path).suffix or ".mp3"
            raw = OUTPUT_DIR / f"{track_id_2}{ext}"
            final = OUTPUT_DIR / f"{track_id_2}.{output_format}"
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            download_audio(url, raw)
            if ext.lstrip(".") != output_format:
                convert_audio(raw, final, fmt=output_format)
                raw.unlink(missing_ok=True)
            else:
                final = raw
            dur = probe_duration(final)
            entry2 = TrackEntry(
                file=str(final.relative_to(PROJECT_ROOT)),
                title=f"{title} (v{seq + 1})",
                style=style, lyrics=lyrics, instrumental=instrumental,
                duration=round(dur, 2), suno_url=url, source_idea=idea,
            )
            m = Manifest.load()
            m.upsert_track(track_id_2, entry2)
            m.save_atomic()
            results.append((track_id_2, final))

        page.close()
        return results

    try:
        with ThreadPoolExecutor(max_workers=parallel) as executor:
            futures = {}
            for round_idx in range(rounds):
                tab_idx = round_idx % parallel
                f = executor.submit(run_round, round_idx, tab_idx)
                futures[f] = round_idx

            for future in as_completed(futures):
                round_idx = futures[future]
                try:
                    results = future.result()
                    for track_id, path in results:
                        generated[track_id] = path
                        console.print(f"  [green]✓[/green] {track_id}")
                except Exception as e:
                    console.print(f"  [red]✗[/red] Round {round_idx}: {e}")
    finally:
        close_session(pw, ctx)

    _run_audit(generated, keep_top)


def _run_audit(generated: dict[str, Path], keep_top: int):
    """Run audit on generated tracks and update manifest."""
    from .audit import audit_batch, print_audit_report

    if not generated:
        console.print("[red]No tracks generated.[/red]")
        return

    console.print(f"\n[bold]Auditing {len(generated)} tracks...[/bold]")
    results = audit_batch(generated)
    print_audit_report(results)

    # Update manifest with audit verdicts
    manifest = Manifest.load()
    keeps = [r for r in results if r.verdict == "keep"]
    if keep_top > 0:
        keeps = keeps[:keep_top]
    keep_ids = {r.track_id for r in keeps}

    for r in results:
        if r.track_id in manifest.tracks:
            track = manifest.tracks[r.track_id]
            track.rating = max(1, round(r.score / 20))
            if r.track_id in keep_ids:
                track.status = "reviewed"
                track.notes = f"Auto-audit: {r.score:.0f}/100 — {', '.join(r.issues) or 'clean'}"
            else:
                track.status = "generated"
                track.notes = f"Auto-audit: {r.verdict} ({r.score:.0f}/100) — {', '.join(r.issues) or 'clean'}"

    manifest.save_atomic()

    console.print(f"\n[green]Kept {len(keep_ids)}/{len(generated)} tracks[/green]")
    for r in results:
        if r.track_id in keep_ids:
            console.print(f"  [bold]{r.track_id}[/bold]: {r.score:.0f}/100")


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------


@cli.command()
def login():
    """Open vanilla Chromium for Suno login — extracts session cookie.

    Uses stock Playwright (no anti-detection) so Google OAuth popups work.
    Log in normally in the browser window. Cookie is auto-extracted and
    saved to setenv.sh once detected.
    """
    import re as _re
    from .browser import launch_browser_for_login, close_session, PROJECT_ROOT

    pw, ctx = launch_browser_for_login()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()

    # Google OAuth opens a popup window — ensure it gets focus
    def on_page(new_page):
        console.print("[dim]  OAuth popup opened — complete login there.[/dim]")
        new_page.bring_to_front()

    ctx.on("page", on_page)

    page.goto("https://suno.com")

    console.print("\n[bold]Log into Suno in the browser window.[/bold]")
    console.print("Google OAuth, email, Discord — whatever you use.")
    console.print("Cookie will be auto-extracted once you're logged in.\n")

    # Poll for __client cookie (the Clerk session token)
    max_wait = 300
    start = time.monotonic()

    from .browser import _setenv_update, _parse_jwt_from_cookie_str

    while time.monotonic() - start < max_wait:
        cookies = ctx.cookies("https://suno.com")

        # Wait for the full Clerk session to land — both __session JWT (suno.com)
        # and __client (auth.suno.com). __client drives silent JWT refresh later.
        if any(c["name"] in ("__session", "__clerk_db_jwt") for c in cookies):
            relevant = {c["name"]: c["value"] for c in cookies if c["name"].startswith("__")}
            cookie_str = "; ".join(f"{k}={v}" for k, v in relevant.items())
            console.print(f"\n[green]Session cookies found! ({len(relevant)} cookies)[/green]")
            _setenv_update("SUNO_COOKIE", cookie_str)

            # Pull Clerk refresh creds from auth.suno.com domain + JWT sid claim
            auth_cookies = ctx.cookies("https://auth.suno.com")
            clerk_client = next(
                (c["value"] for c in auth_cookies if c["name"] == "__client"),
                "",
            )
            _, payload = _parse_jwt_from_cookie_str(cookie_str)
            session_id = (payload or {}).get("sid", "")
            if clerk_client:
                _setenv_update("CLERK_CLIENT", clerk_client)
            if session_id:
                _setenv_update("CLERK_SESSION_ID", session_id)
            if clerk_client and session_id:
                console.print("[green]Saved CLERK_CLIENT + CLERK_SESSION_ID — JWT will auto-refresh.[/green]")
            else:
                console.print("[yellow]Warning: Clerk refresh creds incomplete; future sessions may need manual re-login.[/yellow]")

            close_session(pw, ctx)
            console.print("[green]Browser closed. You're all set.[/green]")
            console.print(f"\nTest with:  source setenv.sh && echo $SUNO_COOKIE")
            return

        time.sleep(2)

    console.print("[red]Timed out waiting for login (5 min). Try again.[/red]")
    close_session(pw, ctx)
    sys.exit(1)


def _save_cookie_to_setenv(cookie_value: str, project_root: Path) -> None:
    """Save SUNO_COOKIE to setenv.sh."""
    import re as _re
    setenv_path = project_root / "setenv.sh"
    if setenv_path.exists():
        content = setenv_path.read_text()
    else:
        content = "#!/usr/bin/env bash\n# Project environment variables — NEVER committed to git\n\n"

    if "SUNO_COOKIE=" in content:
        content = _re.sub(
            r'^export SUNO_COOKIE=.*$',
            f'export SUNO_COOKIE="{cookie_value}"',
            content,
            flags=_re.MULTILINE,
        )
    else:
        content = content.rstrip() + f'\n\nexport SUNO_COOKIE="{cookie_value}"\n'

    setenv_path.write_text(content)
    console.print(f"Cookie saved to {setenv_path}")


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
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        close_session(pw, ctx)


if __name__ == "__main__":
    cli()
