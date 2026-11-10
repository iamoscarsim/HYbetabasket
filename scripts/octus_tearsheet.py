#!/usr/bin/env python3
"""
Octus session + the shared browser helpers every stage uses.

Two jobs, and only these two:

1. **Sign in, once.** `login` opens a real browser window on the Octus sign-in
   with your email pre-filled and Continue already clicked. You type the
   password (and MFA) yourself; the session is saved to .auth/ and reused
   after that. No credentials are typed by this script or stored in the
   project, and nothing about the paywall is bypassed.
2. **The browser helpers** — launch, open_app, the search-box driver, the
   Pendo-tour dismisser, the no-access dialog handler — imported by
   capture_tearsheet_html.py, which is where tear sheets are actually
   captured.

Usage
-----
    python scripts/octus_tearsheet.py login     # one-time sign-in
    python scripts/octus_tearsheet.py browse    # open the signed-in browser

Re-run `login` only when the session expires. Note that app.octus.com and
FinDox hold *separate* sessions: the app can look signed in while the FinDox
SSO has lapsed, which shows up as truncated or unreachable tear sheets rather
than as a login error.
"""

from __future__ import annotations

import argparse
import random
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, Page, BrowserContext

BASE = Path(__file__).resolve().parent.parent   # project root (scripts/ is one level down)
PROFILE_DIR = BASE / ".auth" / "profile"   # shared with the one-time login

APP_URL = "https://app.octus.com/v3#/"
LOGIN_EMAIL = "oscar.sim@abcarval.com"      # pre-filled at login; edit if needed


def human_pause(a: float = 0.5, b: float = 1.3) -> None:
    """Sleep a randomized, human-scale moment. Real people don't act on a
    perfectly even cadence; jitter makes the session look like clicking rather
    than scripting, and is gentler on the server."""
    return  # 2026-10-10: all artificial pauses removed (was 15% of range)


# --------------------------------------------------------------------------- #
# Browser plumbing
# --------------------------------------------------------------------------- #
# Octus embeds Pendo (product-tour overlays). Its tours pop up intermittently
# and steal keyboard focus, which silently breaks typing into the search bar.
# Pendo is pure onboarding UI — blocking it doesn't affect search, fundamentals,
# or downloads. We stop it two ways: refuse its network requests, and hide any
# Pendo DOM that still renders (via an observer installed on every page).
_PENDO_OBSERVER_JS = """
() => {
  const kill = () => document.querySelectorAll(
    '[id^="pendo"], [class*="_pendo"], [class*="pendo-"]'
  ).forEach(e => {
    e.style.setProperty('display', 'none', 'important');
    e.style.setProperty('pointer-events', 'none', 'important');
  });
  kill();
  new MutationObserver(kill).observe(
    document.documentElement, {childList: true, subtree: true}
  );
}
"""


def launch(p, headless: bool) -> BrowserContext:
    """A persistent Chromium profile keeps cookies AND the in-memory-style
    session storage the Octus/FinDox SSO relies on, so one login sticks."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE_DIR),
        headless=headless,
        accept_downloads=True,
        viewport={"width": 1680, "height": 1200},
        device_scale_factor=2,
    )
    ctx.route(re.compile(r"pendo\.io"), lambda route: route.abort())
    ctx.add_init_script(_PENDO_OBSERVER_JS)
    return ctx


_DISMISS_GUIDES_JS = """
() => {
  let n = 0;
  document.querySelectorAll(
    '[id^="pendo"], [class*="_pendo"], [id*="pendo-guide"], [class*="pendo-"]'
  ).forEach(e => {
    e.style.setProperty('display', 'none', 'important');
    e.style.setProperty('pointer-events', 'none', 'important');
    n++;
  });
  return n;
}
"""


def dismiss_guides(page: Page) -> None:
    """Hide Pendo onboarding tours. They pop up intermittently and steal
    keyboard focus, which otherwise makes typing into the search bar silently
    fail. A person would just close the tour; this does the same, reliably."""
    try:
        page.evaluate(_DISMISS_GUIDES_JS)
    except Exception:
        pass


# Some tear sheets exist but sit outside the current subscription. Octus then
# shows a modal — "Your current subscription does not include access to this
# content..." with a phone-number field and a Request Access button. Left open,
# it blocks the whole app (searches for every later company silently fail), so
# it must be cancelled. We only ever click Cancel — never Request Access.
_NO_ACCESS_RE = re.compile(r"subscription does not include access", re.I)


def dismiss_no_access(page: Page) -> bool:
    """If the 'not in your subscription' modal is up, click Cancel (Escape as
    fallback) and return True. Returns False when the modal isn't present."""
    try:
        msg = page.get_by_text(_NO_ACCESS_RE).first
        if not msg.is_visible():
            return False
    except Exception:
        return False
    try:
        page.get_by_role(
            "button", name=re.compile(r"cancel|close|no thanks|not now", re.I)
        ).first.click(timeout=3000)
    except Exception:
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
    human_pause(0.3, 0.7)
    return True


def app_signed_out(page: Page) -> bool:
    txt = ""
    try:
        txt = page.inner_text("body", timeout=5000)
    except Exception:
        pass
    return "Log in to continue" in txt or "Sign in to continue" in txt


def open_app(page: Page) -> None:
    for attempt in range(3):             # a slow load must not kill a long run
        try:
            page.goto(APP_URL, wait_until="domcontentloaded", timeout=45000)
            break
        except Exception:
            if attempt == 2:
                raise
            page.wait_for_timeout(2000)
    # Wait for the SPA to actually become interactive rather than guessing with
    # a fixed sleep — it silently swallows keystrokes while still hydrating.
    try:
        page.wait_for_selector("input.r-base-input--input", state="visible", timeout=30000)
    except Exception:
        pass
    page.wait_for_timeout(300)
    dismiss_guides(page)
    dismiss_no_access(page)  # a leftover modal here blocks every later search


# --------------------------------------------------------------------------- #
# One-time interactive login
# --------------------------------------------------------------------------- #
def do_login() -> int:
    with sync_playwright() as p:
        ctx = launch(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        # Enter through the Octus marketing site's Log In (SSO path), which is
        # what works for Octus-managed accounts.
        page.goto("https://octus.com/", wait_until="domcontentloaded")
        try:
            page.get_by_role("link", name=re.compile(r"log ?in|sign ?in", re.I)).first.click(timeout=8000)
        except Exception:
            pass

        # Convenience: pre-fill the email and advance to the password step.
        # The password is never touched by this script.
        try:
            email = page.locator(
                'input[type="email"], input[autocomplete="username"], '
                'input[name*="user" i], input[name*="email" i], input[type="text"]'
            ).first
            email.wait_for(state="visible", timeout=15000)
            email.fill(LOGIN_EMAIL)
            print(f"  Pre-filled email: {LOGIN_EMAIL}")
            try:
                page.get_by_role(
                    "button", name=re.compile(r"continue|next|log ?in|sign ?in|submit", re.I)
                ).first.click(timeout=5000)
                print("  Advanced to the password step.")
            except Exception:
                pass
        except Exception:
            print("  (Could not pre-fill email; enter it yourself in the window.)")

        print("\n  Sign in with your own password (and MFA) in the open window.")
        print("  Leave the window open — it closes itself once you're in.\n")

        # Wait until the app is authenticated.
        deadline = time.time() + 15 * 60
        ok = False
        while time.time() < deadline:
            page.wait_for_timeout(2000)
            if page.is_closed():
                break
            try:
                page.goto(APP_URL, wait_until="domcontentloaded")
            except Exception:
                continue
            page.wait_for_timeout(2500)
            if not app_signed_out(page):
                ok = True
                break

        print("  Signed in — session saved." if ok else "  Timed out / window closed before sign-in.")
        ctx.close()
        return 0 if ok else 1


def do_browse() -> int:
    """Open the signed-in browser for manual poking around. The window is
    yours — the script does nothing but wait, and exits once you close it."""
    with sync_playwright() as p:
        ctx = launch(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(APP_URL, wait_until="domcontentloaded")
        print("  Browser open — it's all yours. Close the window when you're done.")
        try:
            while ctx.pages:
                time.sleep(1)
        except Exception:
            pass
        try:
            ctx.close()
        except Exception:
            pass
    return 0


# --------------------------------------------------------------------------- #
# The actual tear sheet flow
# --------------------------------------------------------------------------- #
def _search_box(page: Page):
    """Return a locator for the TOP-nav search bar specifically.

    The input class `r-base-input--input` is shared by hidden filter inputs
    elsewhere on the page, so we pick by position: visible, near the top, wide."""
    inputs = page.locator("input.r-base-input--input")
    try:
        n = inputs.count()
    except Exception:
        n = 0
    for i in range(n):
        el = inputs.nth(i)
        try:
            if not el.is_visible():
                continue
            b = el.bounding_box()
            if b and b["y"] < 90 and b["width"] > 200:
                return el
        except Exception:
            continue
    return None


def _type_search(page: Page, name: str) -> bool:
    """Put `name` into the top search bar and confirm it actually landed.

    The Octus SPA silently drops keystrokes while hydrating, so we focus the
    box, type via the keyboard, then read the value back and re-type if it
    didn't take. Returns True if the box ends up holding the text."""
    box = _search_box(page)
    for _ in range(4):
        try:
            if box is not None:
                box.click(timeout=5000)
            else:
                page.mouse.click(1188, 25)  # top search bar, viewport 1680x1200
            human_pause(0.3, 0.7)
            # A Pendo tour can pop up on focus and swallow the keystrokes; clear
            # it, then re-focus the box before typing.
            dismiss_guides(page)
            if box is not None:
                box.click(timeout=5000)
            else:
                page.mouse.click(1188, 25)
            page.keyboard.press("Control+A")
            page.keyboard.press("Delete")
            # Slightly uneven keystrokes read like a person, not a script.
            page.keyboard.type(name, delay=random.uniform(10, 30))
            human_pause(0.4, 0.8)
            # Confirm it registered.
            val = ""
            if box is not None:
                try:
                    val = box.input_value() or ""
                except Exception:
                    val = ""
            if box is None or val.strip():
                return True
        except Exception:
            pass
        box = _search_box(page)  # re-resolve in case the DOM shifted
        human_pause(0.4, 0.9)
    return False


def _alias_fundamentals_row(page: Page):
    """Fallback row-finder: the first visible piped row ('NAME | ENTITY') in
    the search dropdown, regardless of whether its text contains the query.

    Octus's search understands aliases — typing 'IHO Verwaltung' surfaces
    Schaeffler Group — so the right result can share no text with the query.
    A person just clicks the top suggestion; this does the same. Bounded to
    the upper part of the page so we only ever pick dropdown rows."""
    try:
        cands = page.get_by_text(re.compile(r"\S\s*\|\s*\S"))
        for i in range(min(cands.count(), 12)):
            el = cands.nth(i)
            try:
                if not el.is_visible():
                    continue
                b = el.bounding_box()
                if b and b["y"] < 700:
                    return el
            except Exception:
                continue
    except Exception:
        pass
    return None


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(
        description="Octus session management: sign in once, or open the "
                    "signed-in browser. Capturing tear sheets lives in "
                    "capture_tearsheet_html.py.")
    ap.add_argument("command", choices=["login", "browse"],
                    help="login: one-time interactive sign-in (you type the "
                         "password). browse: open the signed-in browser to "
                         "look around by hand.")
    args = ap.parse_args()

    return do_login() if args.command == "login" else do_browse()


if __name__ == "__main__":
    sys.exit(main())
