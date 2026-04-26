"""Suno browser automation — generate music via suno.com.

Uses patchright (anti-detection Playwright fork) with a persistent browser
profile. Login + captcha once, then fully automated from there.

Login uses vanilla Playwright Chromium (no anti-detection flags) so Google
OAuth popups work. Generation uses patchright for stealth.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import requests

from patchright.sync_api import (
    BrowserContext,
    Page,
    TimeoutError as PwTimeout,
    sync_playwright,
)

import random

from .manifest import MANIFEST_PATH, PROJECT_ROOT, Manifest, TrackEntry


def human_delay(min_s: float = 1.5, max_s: float = 5.0) -> None:
    """Random delay to mimic human pacing."""
    time.sleep(random.uniform(min_s, max_s))

OUTPUT_DIR = PROJECT_ROOT / "output"
PROFILE_DIR = PROJECT_ROOT / "tmp" / "browser-profile"
SUNO_CREATE_URL = "https://suno.com/create"


# ---------------------------------------------------------------------------
# Clerk JWT auto-refresh
# ---------------------------------------------------------------------------


def _decode_jwt_payload(jwt: str) -> dict | None:
    try:
        payload = jwt.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return None


def _parse_jwt_from_cookie_str(cookie_str: str) -> tuple[str | None, dict | None]:
    """Return (jwt, payload) for the canonical __session token in a cookie string."""
    for part in cookie_str.split(";"):
        part = part.strip()
        if part.startswith("__session=") and not part.startswith("__session_"):
            jwt = part[len("__session="):]
            return jwt, _decode_jwt_payload(jwt)
    return None, None


def _refresh_jwt_clerk(session_id: str, clerk_client: str) -> str | None:
    """Hit Clerk REST API for a fresh JWT. Returns new JWT or None."""
    if not session_id or not clerk_client:
        return None
    try:
        resp = requests.post(
            f"https://auth.suno.com/v1/client/sessions/{session_id}/tokens",
            headers={"Cookie": f"__client={clerk_client}"},
            timeout=15,
        )
        if resp.status_code == 200:
            return resp.json().get("jwt") or None
    except Exception:
        pass
    return None


def _setenv_update(key: str, value: str) -> None:
    """Replace or append `export KEY="VALUE"` in setenv.sh."""
    setenv_path = PROJECT_ROOT / "setenv.sh"
    if setenv_path.exists():
        content = setenv_path.read_text()
        pattern = rf'^export {re.escape(key)}=.*$'
        replacement = f'export {key}="{value}"'
        if re.search(pattern, content, flags=re.MULTILINE):
            content = re.sub(pattern, replacement, content, flags=re.MULTILINE)
        else:
            content = content.rstrip() + f"\n{replacement}\n"
        setenv_path.write_text(content)
    else:
        setenv_path.write_text(f'#!/bin/bash\nexport {key}="{value}"\n')


def refresh_suno_cookie_if_stale(margin_sec: int = 300) -> bool:
    """Refresh SUNO_COOKIE in-process + setenv.sh if JWT expired or expiring soon.

    Requires CLERK_SESSION_ID + CLERK_CLIENT env (populated by `suno login`).
    Returns True if refresh succeeded, False if not needed or not possible.
    """
    cookie_str = os.environ.get("SUNO_COOKIE", "").strip()
    if not cookie_str:
        return False
    jwt, payload = _parse_jwt_from_cookie_str(cookie_str)
    now = int(time.time())
    if jwt and payload and payload.get("exp", 0) > now + margin_sec:
        return False  # still fresh

    session_id = os.environ.get("CLERK_SESSION_ID", "").strip()
    clerk_client = os.environ.get("CLERK_CLIENT", "").strip()
    if not session_id and payload:
        session_id = payload.get("sid", "")
    if not session_id or not clerk_client:
        print("JWT stale but CLERK_SESSION_ID/CLERK_CLIENT not set — run `suno login`.")
        return False

    new_jwt = _refresh_jwt_clerk(session_id, clerk_client)
    if not new_jwt:
        print("Clerk refresh failed (session may also be expired) — run `suno login`.")
        return False

    # Replace __session=<old> with __session=<new> in cookie string
    new_cookie = re.sub(
        r'__session=[^;]+',
        f'__session={new_jwt}',
        cookie_str,
        count=1,
    )
    if "__session=" not in new_cookie:
        new_cookie = (cookie_str.rstrip("; ") + f"; __session={new_jwt}").lstrip("; ")

    os.environ["SUNO_COOKIE"] = new_cookie
    _setenv_update("SUNO_COOKIE", new_cookie)
    new_payload = _decode_jwt_payload(new_jwt) or {}
    exp_str = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(new_payload.get("exp", 0)))
    print(f"Refreshed SUNO_COOKIE via Clerk (new JWT exp: {exp_str})")
    return True


# ---------------------------------------------------------------------------
# Browser lifecycle
# ---------------------------------------------------------------------------


def launch_browser_for_login() -> tuple:
    """Launch vanilla Chromium for login — no anti-detection flags.

    Google OAuth popups work in stock Chromium. Uses the SAME persistent
    profile as generation so login state carries over.
    Returns (playwright, context).
    """
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    # Use stock playwright for login (not patchright) so OAuth works clean
    from playwright.sync_api import sync_playwright as stock_playwright
    pw = stock_playwright().start()
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE_DIR),
        headless=False,
        viewport={"width": 1280, "height": 800},
        args=[
            "--disable-popup-blocking",
            "--class=suno-dell2",
            "--window-position=5380,40",
            "--window-size=1160,1800",
        ],
    )
    return pw, ctx


def launch_browser(headless: bool = False) -> tuple:
    """Launch patchright Chromium for generation — anti-detection enabled.

    Uses the same persistent profile as login so session cookies persist.
    Returns (playwright, context).
    """
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    pw = sync_playwright().start()
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE_DIR),
        headless=headless,
        viewport={"width": 1400, "height": 900},
        timeout=60000,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--class=suno-dell2",
            "--window-position=5380,40",
            "--window-size=1160,1800",
        ],
        ignore_default_args=["--enable-automation"],
    )
    return pw, ctx


def inject_cookies(ctx: BrowserContext) -> bool:
    """Inject SUNO_COOKIE from env into browser context."""
    cookie_str = os.environ.get("SUNO_COOKIE", "").strip()
    if not cookie_str:
        return False
    cookies = []
    for pair in cookie_str.split(";"):
        pair = pair.strip()
        if "=" not in pair:
            continue
        name, value = pair.split("=", 1)
        cookies.append({
            "name": name.strip(),
            "value": value.strip(),
            "domain": ".suno.com",
            "path": "/",
            "httpOnly": False,
            "secure": True,
            "sameSite": "Lax",
        })
    if cookies:
        ctx.add_cookies(cookies)
        print(f"Injected {len(cookies)} cookies from SUNO_COOKIE env var.")
        return True
    return False


def save_session_cookies(ctx: BrowserContext) -> None:
    """Save session cookies + Clerk refresh credentials to setenv.sh."""
    cookies = ctx.cookies("https://suno.com")
    relevant = {c["name"]: c["value"] for c in cookies if c["name"].startswith("__")}
    if not relevant:
        print("Warning: No session cookies found.")
        return
    cookie_str = "; ".join(f"{k}={v}" for k, v in relevant.items())
    _setenv_update("SUNO_COOKIE", cookie_str)
    print(f"Saved {len(relevant)} cookies to setenv.sh")

    # Extract Clerk refresh credentials so future sessions can self-heal.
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
        print("Saved CLERK_CLIENT + CLERK_SESSION_ID — JWT will auto-refresh.")
    else:
        print("Warning: Clerk refresh creds incomplete; future sessions may need manual login.")


def ensure_logged_in(page: Page) -> None:
    """Navigate to create page and wait for login if needed."""
    page.goto(SUNO_CREATE_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(5000)

    # Dismiss any overlay with Escape
    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)

    for attempt in range(60):
        if "/create" in page.url:
            # Check textarea count (works even behind modals)
            count = page.locator("textarea").count()
            if count > 0:
                print(f"Logged in and on create page. ({count} textareas)")
                return
        if attempt == 0:
            print("Waiting for login... Complete it in the browser window.")
        if attempt % 5 == 4:
            # Periodic Escape to dismiss any new popups
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        time.sleep(5)

    die("Timed out waiting for login.")


# ---------------------------------------------------------------------------
# Form interaction
# ---------------------------------------------------------------------------


def enable_advanced_mode(page: Page) -> None:
    """Switch to Advanced mode if not already."""
    adv_btn = page.locator("button").filter(has_text=re.compile(r"^Advanced$"))
    try:
        adv_btn.first.wait_for(timeout=5000)
        adv_btn.first.click()
        page.wait_for_timeout(500)
        print("Advanced mode enabled.")
    except PwTimeout:
        print("Already in advanced mode (or button not found).")


def clear_form(page: Page) -> None:
    """Clear all form fields."""
    for i in range(page.locator("textarea").count()):
        try:
            page.locator("textarea").nth(i).fill("", timeout=2000)
        except Exception:
            pass
    for selector in (
        "input[placeholder*='Title']",
        "input[placeholder*='title']",
        "input[placeholder*='Song']",
        "input[placeholder*='name']",
    ):
        inp = page.locator(selector).first
        try:
            if inp.count() > 0:
                inp.fill("", timeout=2000)
        except Exception:
            pass


def fill_form(
    page: Page,
    title: str,
    style: str,
    lyrics: str = "",
    instrumental: bool = True,
) -> None:
    """Fill the Advanced mode form fields.

    Suno UI changes frequently. We find fields by placeholder text,
    falling back to visible textarea order.
    """
    page.wait_for_timeout(500)

    # Find lyrics textarea — always has "lyrics" or "instrumental" in placeholder
    lyrics_ta = page.locator("textarea[placeholder*='lyrics'], textarea[placeholder*='instrumental']").first
    if lyrics_ta.count() == 0:
        lyrics_ta = page.locator("textarea:visible").first

    if instrumental:
        lyrics_ta.fill("")
        print("Lyrics left blank (instrumental).")
    else:
        lyrics_ta.fill(lyrics)
        print("Filled lyrics textarea.")

    # Find style textarea — it's the other visible textarea that's NOT the lyrics one
    # Use placeholder exclusion: style field never contains "lyrics" or "instrumental"
    visible_tas = page.locator("textarea:visible")
    style_ta = None
    for i in range(visible_tas.count()):
        ta = visible_tas.nth(i)
        ph = (ta.get_attribute("placeholder") or "").lower()
        if "lyrics" not in ph and "instrumental" not in ph and "ask me" not in ph and "describe" not in ph:
            style_ta = ta
            break
    if style_ta is None:
        # Fallback: second visible textarea
        style_ta = visible_tas.nth(1) if visible_tas.count() > 1 else visible_tas.first

    try:
        style_ta.wait_for(timeout=3000)
        style_ta.fill(style)
        print(f"Filled style: {style[:60]}...")
    except PwTimeout:
        print("Warning: Could not find style textarea.")

    # Title input
    for selector in (
        "input[placeholder*='Title']",
        "input[placeholder*='title']",
        "input[placeholder*='Song']",
        "input[placeholder*='name']",
    ):
        title_input = page.locator(selector).first
        try:
            if title_input.count() == 0:
                continue
            title_input.wait_for(state="visible", timeout=2000)
            title_input.scroll_into_view_if_needed(timeout=2000)
            title_input.fill(title)
            print(f"Filled title: {title}")
            break
        except Exception:
            continue
    else:
        print("Warning: Could not find title input.")

    page.wait_for_timeout(500)


def click_create(page: Page) -> None:
    """Click the Create button."""
    create_btn = page.locator("button").filter(has_text=re.compile(r"Create"))
    visible = [
        create_btn.nth(i)
        for i in range(create_btn.count())
        if create_btn.nth(i).is_visible()
    ]

    if not visible:
        ss = PROJECT_ROOT / "tmp" / "suno_no_create_btn.png"
        ss.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(ss))
        die(f"Could not find Create button. Screenshot: {ss}")

    target = visible[-1]
    target.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    target.click()
    print(f"Clicked Create button ({len(visible)} visible, picked last).")


# ---------------------------------------------------------------------------
# Audio capture helpers
# ---------------------------------------------------------------------------


def setup_audio_interceptor(page: Page, audio_urls: list[str], armed: list[bool] | None = None) -> None:
    """Intercept network responses to capture audio URLs.

    If armed list is provided, only captures when armed[0] is True.
    This prevents feed URLs from contaminating the capture list.
    """

    def on_response(response):
        # Skip if not armed (feed is loading, not generating yet)
        if armed is not None and not armed[0]:
            return
        url = response.url
        ct = response.headers.get("content-type", "")
        # Skip static assets
        if any(url.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".ico", ".css", ".js")):
            return
        if "image/" in ct:
            return
        is_audio = (
            any(ext in url for ext in (".mp3", ".wav", ".m4a", ".ogg"))
            or "audio" in ct
        )
        if is_audio and response.status == 200 and url not in audio_urls and "sil-" not in url and "/None" not in url:
            audio_urls.append(url)
            print(f"  [network] Audio: {url[:80]}...")
        if "application/json" in ct and response.status == 200:
            try:
                body = response.text()
                for pattern in (
                    r'"audio_url"\s*:\s*"(https://[^"]+\.mp3[^"]*)"',
                    r'"song_path"\s*:\s*"(https://[^"]+)"',
                    r'"audio"\s*:\s*"(https://[^"]+\.mp3[^"]*)"',
                    r'"(https://cdn[^"]*suno[^"]*\.mp3[^"]*)"',
                ):
                    for match in re.finditer(pattern, body):
                        found = match.group(1)
                        if found not in audio_urls and "sil-" not in found and "/None" not in found:
                            audio_urls.append(found)
                            print(f"  [api] Audio URL: {found[:80]}...")
            except Exception:
                pass

    page.on("response", on_response)


def download_audio(url: str, dest: Path) -> None:
    """Download audio file from URL."""
    import requests

    print(f"Downloading: {url[:100]}...")
    resp = requests.get(url, timeout=120, stream=True)
    if resp.status_code != 200:
        die(f"Download failed (HTTP {resp.status_code})")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as fh:
        for chunk in resp.iter_content(65536):
            fh.write(chunk)
    print(f"Saved: {dest} ({dest.stat().st_size // 1024} KB)")


def probe_duration(path: Path) -> float:
    """Get audio duration via ffprobe."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(path)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        for s in json.loads(result.stdout).get("streams", []):
            if s.get("duration"):
                return float(s["duration"])
    except Exception:
        pass
    return 0.0


def convert_audio(src: Path, dest: Path, fmt: str = "flac") -> None:
    """Convert audio to target format via ffmpeg."""
    codec_map = {
        "flac": ["-c:a", "flac"],
        "ogg": ["-c:a", "libvorbis", "-q:a", "6"],
        "wav": ["-c:a", "pcm_s16le"],
        "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    }
    codec_args = codec_map.get(fmt, codec_map["flac"])
    print(f"Converting to {fmt.upper()}: {dest.name}")
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), *codec_args, str(dest)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(result.stderr[-500:])
        die(f"ffmpeg conversion failed.")
    print(f"{fmt.upper()}: {dest} ({dest.stat().st_size // 1024} KB)")


# ---------------------------------------------------------------------------
# Core generation
# ---------------------------------------------------------------------------


def generate_track(
    page: Page,
    audio_urls: list[str],
    track_id: str,
    title: str,
    style: str,
    lyrics: str = "",
    instrumental: bool = True,
    output_dir: Path = OUTPUT_DIR,
    timeout_sec: int = 300,
    output_format: str = "flac",
    source_idea: str = "",
    interceptor_armed: list[bool] | None = None,
) -> TrackEntry | None:
    """Generate a single track via the Suno web UI.

    Returns TrackEntry on success, None on timeout.
    """
    print(f"\n{'=' * 60}")
    print(f"  GENERATING: {track_id}")
    print(f"  Title: {title}")
    print(f"  Style: {style[:80]}...")
    print(f"{'=' * 60}\n")

    # Navigate to create page if not already there
    if "/create" not in page.url:
        page.goto(SUNO_CREATE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)

    human_delay(2, 4)
    enable_advanced_mode(page)
    human_delay(1, 3)
    clear_form(page)
    human_delay(1, 2)
    fill_form(page, title, style, lyrics, instrumental=instrumental)
    human_delay(2, 5)

    # Clear captured URLs and arm interceptor right before clicking Create
    # This prevents feed URLs from contaminating the capture list
    audio_urls.clear()
    if interceptor_armed is not None:
        interceptor_armed[0] = True

    pre_dom_srcs = set()
    for el in [page.locator("audio source"), page.locator("audio[src]")]:
        for i in range(el.count()):
            src = el.nth(i).get_attribute("src")
            if src:
                pre_dom_srcs.add(src)

    click_create(page)
    captcha_prompted = False

    # Wait for audio
    print(f"\nWaiting for generation (up to {timeout_sec}s)...")
    print("If captcha appears, solve it in the browser window.\n")
    deadline = time.monotonic() + timeout_sec
    audio_url = None

    while time.monotonic() < deadline:
        page.wait_for_timeout(5000)
        elapsed = int(time.monotonic() - (deadline - timeout_sec))

        # Check for captcha
        captcha_frame = page.locator(
            "iframe[title*='hCaptcha'], iframe[src*='hcaptcha']"
        )
        if captcha_frame.count() > 0 and not captcha_prompted:
            captcha_prompted = True
            print("\n" + "=" * 60)
            print("  hCAPTCHA DETECTED — solve it in the browser window")
            print("=" * 60 + "\n")
        elif captcha_prompted and captcha_frame.count() == 0:
            print("  Captcha solved! Resuming wait...")
            captcha_prompted = False

        # Check network-intercepted URLs (list was cleared before Create click)
        if audio_urls:
            audio_url = audio_urls[-1]
            print(f"  Audio captured from network! ({elapsed}s)")
            break

        # Check DOM for new audio elements
        audio_els = page.locator("audio source, audio[src]")
        for i in range(audio_els.count()):
            src = audio_els.nth(i).get_attribute("src")
            if (
                src
                and src.startswith("http")
                and src not in pre_dom_srcs
                and "sil-" not in src
            ):
                audio_url = src
                print(f"  New audio in DOM! ({elapsed}s)")
                break
        if audio_url:
            break

        print(f"  Waiting... ({elapsed}s)")

    if not audio_url:
        ss = PROJECT_ROOT / "tmp" / f"suno_timeout_{track_id}.png"
        ss.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(ss))
        print(f"  TIMEOUT: No audio after {timeout_sec}s. Screenshot: {ss}")
        return None

    # Download and convert
    ext = Path(urlparse(audio_url).path).suffix or ".mp3"
    raw_path = output_dir / f"{track_id}{ext}"
    final_path = output_dir / f"{track_id}.{output_format}"

    output_dir.mkdir(parents=True, exist_ok=True)
    download_audio(audio_url, raw_path)

    if ext.lstrip(".") != output_format:
        convert_audio(raw_path, final_path, fmt=output_format)
        raw_path.unlink(missing_ok=True)
    else:
        final_path = raw_path

    duration = probe_duration(final_path)

    entry = TrackEntry(
        file=str(final_path.relative_to(PROJECT_ROOT)),
        title=title,
        prompt=lyrics if not instrumental else "",
        style=style,
        lyrics=lyrics,
        instrumental=instrumental,
        duration=round(duration, 2),
        suno_url=audio_url,
        source_idea=source_idea,
    )

    # Save to manifest
    manifest = Manifest.load()
    manifest.upsert_track(track_id, entry)
    manifest.save_atomic()

    print(f"\nTrack ready: {final_path}")
    return entry


# ---------------------------------------------------------------------------
# Session management
# ---------------------------------------------------------------------------


def open_session() -> tuple:
    """Open a browser session ready for generation. Returns (pw, ctx, page, audio_urls, armed)."""
    refresh_suno_cookie_if_stale()
    print("Launching browser...")
    pw, ctx = launch_browser()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    audio_urls: list[str] = []
    armed = [False]  # Only capture URLs after Create is clicked
    setup_audio_interceptor(page, audio_urls, armed=armed)

    # Inject cookies
    inject_cookies(ctx)
    clerk_client = os.environ.get("CLERK_CLIENT", "").strip()
    if clerk_client:
        ctx.add_cookies([{
            "name": "__client",
            "value": clerk_client,
            "domain": "auth.suno.com",
            "path": "/",
            "httpOnly": True,
            "secure": True,
            "sameSite": "None",
        }])
        print("Injected Clerk __client cookie.")

    ensure_logged_in(page)
    return pw, ctx, page, audio_urls, armed


def close_session(pw, ctx) -> None:
    """Cleanly close browser."""
    try:
        ctx.close()
    except Exception:
        pass
    try:
        pw.stop()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Util
# ---------------------------------------------------------------------------


def die(msg: str) -> None:
    import sys

    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)
