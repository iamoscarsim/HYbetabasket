#!/usr/bin/env python3
"""
Stage 1b: capture each tear sheet's on-screen page as HTML + visible text.

The FinDox "Full Tear Sheet" PDF export is image-only (screenshots), so the
PDF path needs OCR. The on-screen tear sheet page, however, is real HTML text
— verified 100% content-complete vs the PDF (80+ values, character-exact).
This script walks the same search -> Fundamentals -> tear sheet click-path as
the PDF downloader, but instead of clicking the download button it scrolls the
page (to trigger lazy rendering) and saves:

    runs/<YYYYMMDD>/capture/<stem>.html   raw page source (fallback / audit)
    runs/<YYYYMMDD>/capture/<stem>.txt    visible text (the extraction source)

Reads the run's own companies.txt (runs/<YYYYMMDD>/companies.txt) — see runs.py
for the run-folder model. A merged manifest.csv is rewritten after every
company, and re-runs skip companies whose capture already passed the sanity
checks. On disruption: re-run the same command (add --run <YYYYMMDD> if the run
started on an earlier day) — never point this at a fresh folder to recover.

Sanity checks per capture (fail -> status "bad-capture", retried on re-run):
text length >= 8000 chars and required sections present (Capital Structure,
Financial Summary, Liquidity).

Usage
-----
    python scripts/capture_tearsheet_html.py                  # today's run
    python scripts/capture_tearsheet_html.py --run 20260725   # resume an earlier run
    python scripts/capture_tearsheet_html.py --redo           # recapture everything
    python scripts/capture_tearsheet_html.py --headless       # hide the browser window
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from octus_tearsheet import (
    launch, open_app, app_signed_out, _type_search, dismiss_no_access, human_pause,
    _alias_fundamentals_row,
)

import runs

TS_URL = re.compile(r"fundamentals-v2/\d+/tear-sheet")
MIN_TEXT_CHARS = 8000
# "Footnotes" closes every complete tear sheet, so it doubles as the
# end-of-page sentinel: without it the sanity check accepted pages that had
# stopped rendering partway down (see capture()).
REQUIRED_SECTIONS = ["Capital Structure", "Financial Summary", "Liquidity", "Footnotes"]
MANIFEST_FIELDS = ["requested_name", "file", "chars", "status", "note"]


HEADER = re.compile(r"Fundamentals \| Companies \| (.+?) \| Tear Sheet")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def header_matches(text: str, *names: str) -> tuple[bool, str]:
    """Does the page's own 'Fundamentals | Companies | X | Tear Sheet' breadcrumb
    name the company that was asked for (or its known FinDox alias)? Guards
    against the search row-click landing on a different issuer."""
    m = HEADER.search(text)
    if not m:
        return False, "no breadcrumb"
    got = _norm(m.group(1))
    for n in names:
        n = _norm(n or "")
        if n and (n in got or got in n):
            return True, m.group(1)
    return False, m.group(1)


def worklist(rd: Path) -> list[tuple[str, str, str, str]]:
    """(requested_name, file stem, findox_name, hint_status) for every company
    in this run's companies.txt.

    aliases.csv (project root, the one cross-run file) only enriches entries: a
    stable file stem so a company keeps its filename between runs, the FinDox
    alias (e.g. IHO Verwaltung -> Schaeffler) used as a fallback search term,
    and a known `no-access` status so those names aren't pointlessly
    re-searched. Companies with no alias row get a stem derived from their name.
    """
    hints = runs.load_aliases()
    items = []
    for name in runs.read_companies(rd):
        h = hints.get(name, {})
        items.append((name, runs.stem_for(name, h),
                      (h.get("findox_name") or "").strip(),
                      (h.get("status") or "").strip()))
    return items


def load_manifest(man: Path) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    if man.exists():
        with man.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("requested_name"):
                    rows[r["requested_name"]] = dict(r)
    return rows


def save_manifest(man: Path, rows: dict[str, dict]) -> None:
    with man.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows.values())


def _debug_shot(page, name: str) -> None:
    """Screenshot where a name got stuck, so a miss can be seen, not guessed."""
    try:
        out = Path(__file__).resolve().parent.parent / "runs" / "_debug"
        out.mkdir(exist_ok=True)
        page.screenshot(path=str(out / (re.sub(r"\W+", "_", name) + ".png")))
    except Exception:
        pass


def _ensure_fund_tab(fund) -> None:
    """The dropdown re-renders as results trickle in and drops back to the All
    tab, where the row matcher then grabs a non-Fundamentals row (an Analysis
    page, or the Companies dashboard) and the capture sits there. The active
    tab carries class "active" (no aria-selected); re-click if it isn't."""
    try:
        t = fund.first
        if "active" not in (t.get_attribute("class") or "").split():
            t.click(timeout=3000)
            time.sleep(1.2)
    except Exception:
        pass


def _find_fund_row(page, name: str, fund, patience: float = 10.0):
    """The Fundamentals result row for `name` (top suggestion after 5s, for
    issuers FinDox lists under another name). Keeps the Fundamentals tab
    active while it looks. Returns a locator or None."""
    core = re.escape(name)
    started = time.time()
    while time.time() < started + patience:
        _ensure_fund_tab(fund)
        loc = page.get_by_text(re.compile(rf"{core}.*\|", re.I))
        try:
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        except Exception:
            pass
        if time.time() > started + 5:
            row = _alias_fundamentals_row(page)
            if row is not None:
                return row
        human_pause(0.6, 1.2)
    return None


def _press_row(page, row, style: int) -> None:
    """Click a result row. Style 0 = plain click on the name text; 1 = real
    mouse path (move, hover, down, up); 2 = keyboard (first suggestion)."""
    txt = row.locator(".base-search-results--section--item--text").first
    target = txt if txt.count() > 0 else row
    if style == 0:
        target.click(timeout=5000)
    elif style == 1:
        bb = target.bounding_box()
        cx, cy = bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2
        page.mouse.move(cx - 50, cy + 30)
        page.wait_for_timeout(150)
        page.mouse.move(cx, cy, steps=10)
        page.wait_for_timeout(350)
        page.mouse.down()
        page.wait_for_timeout(90)
        page.mouse.up()
    else:
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(300)
        page.keyboard.press("Enter")


def goto_tearsheet(page, name: str):
    """Search -> Fundamentals tab -> result row -> tear sheet URL. Same flow
    the PDF downloader uses, minus the download click.

    The row click is the fragile step: the dropdown keeps re-rendering while
    results trickle in, and a click that lands mid-render does nothing, so the
    capture used to sit there until a human pressed the row. Now: let the
    results settle, click, and if nothing opens within a few seconds press
    again with a different style (plain -> real mouse path -> keyboard)."""
    fund = page.get_by_role("tab", name=re.compile("Fundamentals", re.I))
    if not _type_search(page, name):
        open_app(page)
        return False
    try:
        fund.first.wait_for(state="visible", timeout=12000)
    except Exception:
        _debug_shot(page, name)
        open_app(page)
        return False
    page.wait_for_timeout(1500)          # let the result list stop re-rendering
    known = set(page.context.pages)

    for attempt in range(3):
        _ensure_fund_tab(fund)
        page.wait_for_timeout(800)
        row = _find_fund_row(page, name, fund, patience=10 if attempt == 0 else 4)
        if row is None:
            if attempt == 0:
                try:
                    seen = page.evaluate("() => [...document.querySelectorAll('*')].filter(e => e.children.length === 0 && e.innerText && e.getBoundingClientRect().top < 700 && e.getBoundingClientRect().height > 0).map(e => e.innerText.trim()).filter(t => t && t.length < 90).slice(0, 40).join(' // ')")
                    print("   [no row] visible: " + seen[:600], flush=True)
                except Exception:
                    pass
                break
            continue
        try:
            _press_row(page, row, attempt)
        except Exception as e:
            print(f"   [press {attempt} failed] {type(e).__name__}: {str(e)[:120]}", flush=True)
            continue
        # Opened? The tear sheet loads either in this tab or in a NEW tab
        # (~50s) — hand a new tab back at once so the caller can pipeline.
        until = time.time() + 9
        while time.time() < until:
            if TS_URL.search(page.url):
                return True
            fresh = [p for p in page.context.pages if p not in known and p is not page]
            if fresh:
                return fresh[0]
            if dismiss_no_access(page):
                return False
            if "/v3#/" not in page.url or page.url.rstrip("/").split("#")[-1] not in ("", "/"):
                break                      # app navigated (SSO hand-off under way)
            page.wait_for_timeout(300)
        else:
            print(f"   [no response to press {attempt}; trying again]", flush=True)
            continue
        # Navigated somewhere: give the SSO hand-off the long wait.
        end = time.time() + 40
        while time.time() < end:
            if TS_URL.search(page.url):
                return True
            fresh = [p for p in page.context.pages if p not in known and p is not page]
            if fresh:
                return fresh[0]
            if dismiss_no_access(page):
                return False
            page.wait_for_timeout(300)
        break
    print(f"   [stuck] url={page.url[:70]}", flush=True)
    _debug_shot(page, name)
    open_app(page)
    return False


def capture(page) -> tuple[str, str]:
    """Scroll the tear sheet to force full render, return (html, text).
    Settles on page-text stability instead of networkidle (the app keeps
    background connections open, so networkidle burned its full 20s timeout)."""
    def _len():
        try:
            return page.evaluate("() => document.body.innerText.length")
        except Exception:
            return -1
    try:
        h = page.evaluate("() => document.body.scrollHeight")
        for _ in range(0, int(h) + 1200, 1200):
            page.mouse.wheel(0, 1200)
            page.wait_for_timeout(150)
    except Exception:
        pass
    # Lazy sections render only as they scroll into view: keep nudging down
    # until the Footnotes sentinel shows up (bad-capture fix, 2026-10-10).
    for _ in range(60):
        try:
            if "Footnotes" in page.inner_text("body"):
                break
            page.keyboard.press("End")
            page.mouse.wheel(0, 3000)
        except Exception:
            pass
        page.wait_for_timeout(500)
    last, stable = -2, 0
    for _ in range(40):                      # up to ~12s, normally ~1s
        n = _len()
        stable = stable + 1 if n == last and n > 0 and "Footnotes" in page.inner_text("body") else 0
        if stable >= 2:
            break
        last = n
        page.wait_for_timeout(300)
    return page.content(), page.inner_text("body")


def main() -> int:
    ap = argparse.ArgumentParser(description="Capture tear sheet pages as HTML + text.")
    ap.add_argument("--headless", action="store_true", help="Hide the browser window.")
    ap.add_argument("--retry-failed", action="store_true",
                    help="Also retry companies that failed on an earlier pass (default: skip them, deal with them later).")
    ap.add_argument("--redo", action="store_true", help="Recapture even if a good capture exists.")
    ap.add_argument("--delay", type=float, default=0, help="Seconds between companies (default none).")
    ap.add_argument("--only", help="Comma-separated names: capture just these.")
    runs.add_run_arg(ap)
    args = ap.parse_args()

    rd = runs.run_dir(args.run)
    print(f"Run folder: {rd}")
    items = worklist(rd)          # before mkdir: a run that can't start makes no folder
    out_dir = runs.capture_dir(rd)
    out_dir.mkdir(parents=True, exist_ok=True)
    man = out_dir / "manifest.csv"
    rows = load_manifest(man)

    todo = []
    for name, stem, matched, hint_status in items:
        prev = rows.get(name)
        txt = out_dir / f"{stem}.txt"
        if (not args.redo and prev and prev.get("status") == "ok"
                and txt.exists() and txt.stat().st_size >= MIN_TEXT_CHARS):
            print(f"  have  {name}")
            continue
        if not args.redo and (prev or {}).get("status") == "no-access":
            print(f"  skip  {name} (no-access; --redo to re-check)")
            continue
        if (not args.redo and not args.retry_failed and prev
                and prev.get("status") not in (None, "", "ok")):
            print(f"  skip  {name} (failed earlier: {prev.get('status')}; --retry-failed to retry)")
            continue
        if not args.redo and prev is None and hint_status == "no-access":
            # Known from the legacy PDF manifest — record it here too so the
            # capture manifest is self-contained, and don't burn a search.
            rows[name] = {"requested_name": name, "file": "", "chars": "0",
                          "status": "no-access",
                          "note": "Per aliases.csv; --redo to re-check."}
            print(f"  skip  {name} (no-access per aliases.csv)")
            continue
        if args.only and name not in [x.strip() for x in args.only.split(",")]:
            continue
        todo.append((name, stem, matched))
    if rows:
        save_manifest(man, rows)
    if not todo:
        print("Nothing to do — every company already has a good capture. (--redo to refresh.)")
        return 0
    print(f"{len(todo)} of {len(items)} to capture\n")

    with sync_playwright() as p:
        ctx = launch(p, headless=args.headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        open_app(page)
        if app_signed_out(page):
            print("  Not signed in. Run:  python scripts/octus_tearsheet.py login")
            ctx.close()
            return 2

        direct_urls = {}
        uf = rd / "urls.txt"
        if uf.exists():
            for ln in uf.read_text(encoding="utf-8").splitlines():
                if "|" in ln and not ln.lstrip().startswith("#"):
                    n_, u_ = ln.split("|", 1)
                    direct_urls[n_.strip()] = u_.strip()
        ok = 0
        RUN_T0 = time.time()
        pending = []   # (name, stem, matched, tab, t_started) -- tabs still loading

        def record(name, stem, status, note, chars):
            rows[name] = {"requested_name": name, "file": f"{stem}.txt" if status == "ok" else "",
                          "chars": str(chars), "status": status, "note": note}
            save_manifest(man, rows)   # crash-safe: manifest current after every company

        def finish(name, stem, matched, tab):
            """Capture a loaded tear-sheet tab, validate, save, record."""
            nonlocal ok
            status, note, chars = "error", "", 0
            try:
                html, text = capture(tab)
                chars = len(text)
                missing = [x for x in REQUIRED_SECTIONS if x.lower() not in text.lower()]
                same, got = header_matches(text, name, matched)
                if not same:
                    status = "wrong-company"
                    note = f"page is '{got}', asked for '{name}'" + (f" (alias '{matched}')" if matched else "")
                elif chars < MIN_TEXT_CHARS or missing:
                    status = "bad-capture"
                    note = f"chars={chars}, missing sections: {missing}"
                else:
                    (out_dir / f"{stem}.html").write_text(html, encoding="utf-8")
                    (out_dir / f"{stem}.txt").write_text(text, encoding="utf-8")
                    status = "ok"
                    ok += 1
                    runs.record_alias(name, matched or name, stem)
            except Exception as e:
                note = str(e)[:200]
            el = time.time() - RUN_T0
            done_n = ok
            eta = (el / done_n) * (len(todo) - done_n) / 60 if done_n else 0
            print(f"   {name}: {status} {chars} chars {note}  [{done_n}/{len(todo)} ok, "
                  f"{el/60:.1f} min elapsed, {el/max(done_n,1):.0f}s avg, ~{eta:.0f} min left]", flush=True)
            record(name, stem, status, note, chars)

        def drain(final=False):
            """Capture every pending tab whose tear sheet has loaded."""
            while pending:
                progressed = False
                for item in list(pending):
                    name, stem, matched, tab, t0 = item
                    try:
                        loaded = bool(TS_URL.search(tab.url))
                    except Exception:
                        loaded = False
                    if loaded:
                        tab.bring_to_front()
                        finish(name, stem, matched, tab)
                        try:
                            tab.close()
                        except Exception:
                            pass
                        pending.remove(item)
                        progressed = True
                    elif time.time() - t0 > 150:
                        print(f"   {name}: not-reached (tab never loaded)", flush=True)
                        record(name, stem, "not-reached", f"tab stuck at {tab.url[:60]}", 0)
                        try:
                            tab.close()
                        except Exception:
                            pass
                        pending.remove(item)
                        progressed = True
                if not final:
                    return
                if not progressed:
                    page.wait_for_timeout(1000)

        for i, (name, stem, matched) in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {name} ...", flush=True)
            try:
                if name in direct_urls:      # runs/<date>/urls.txt: skip the search
                    page.goto(direct_urls[name], wait_until="domcontentloaded")
                    try:
                        page.wait_for_function("() => document.body.innerText.includes('Footnotes')", timeout=60000)
                    except Exception:
                        print("   (direct URL: Footnotes never appeared; page text follows)", flush=True)
                        print("   " + page.inner_text("body")[:300].replace(chr(10), " | "), flush=True)
                    reached = True
                else:
                    reached = goto_tearsheet(page, name)
                if not reached and matched and matched.lower() != name.lower():
                    print(f"   retrying under FinDox name: {matched}", flush=True)
                    open_app(page)
                    reached = goto_tearsheet(page, matched)
                if reached is True:
                    finish(name, stem, matched, page)
                elif reached:
                    pending.append((name, stem, matched, reached, time.time()))
                else:
                    print(f"   {name}: not-reached", flush=True)
                    record(name, stem, "not-reached", f"tear sheet not reached (last URL {page.url[:60]})", 0)
            except Exception as e:
                print(f"   {name}: error {str(e)[:120]}", flush=True)
                record(name, stem, "error", str(e)[:200], 0)
            page.bring_to_front()
            drain()
            if i < len(todo):
                open_app(page)
                if args.delay > 0:
                    time.sleep(args.delay)
        drain(final=True)

        print(f"\nDone: {ok}/{len(todo)} captured into {out_dir}\\")
        ctx.close()
        return 0 if ok == len(todo) else 1


if __name__ == "__main__":
    sys.exit(main())
