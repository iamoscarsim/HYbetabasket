#!/usr/bin/env python3
"""
Stage 1c: capture each company's Comparables tab — the Octus peer table.

Factor 1 of the rubric is "Financial Metrics vs. Peers", but the tear sheet is
single-issuer: it states a sector median only in passing, in CreditAI prose,
for a minority of companies. The Comparables tab is where Octus actually keeps
the peer set — one column per peer, and rows carrying the exact metrics the
rubric scores on (Net Leverage, Total First Lien Debt Net Leverage, Pro Forma
EBITDA Net Cash Interest Coverage). Subject and peers sit in the same table on
the same definitions, so a peer median computed here is directly comparable to
the subject's own figure — no basis mismatch.

The tab is a sibling of the tear sheet on the same company id, so this reuses
the tear sheet click-path and then swaps the last path segment:

    fundamentals-v2/<id>/tear-sheet  ->  fundamentals-v2/<id>/comparables

Saves per company:

    runs/<YYYYMMDD>/comps/<stem>.html   raw page source (audit / re-parse)
    runs/<YYYYMMDD>/comps/<stem>.txt    visible text
    runs/<YYYYMMDD>/comps/manifest.csv  peer counts + status, rewritten per company

Peer names come from the header row, but four of nine columns render the
company as a logo rather than text, so the header parser reads img alt/title
as well as cell text — without that those columns come back unlabelled.

Sanity checks per capture (fail -> status "bad-capture", retried on re-run):
the credit-metric rows present, the table's closing row present (the comps
page has no "Footnotes"-style text sentinel, so the last row label does that
job), and at least MIN_PEERS peer columns.

On disruption: re-run the same command (add --run <YYYYMMDD> if the run
started on an earlier day) — never point this at a fresh folder to recover.

Usage
-----
    python scripts/capture_comps.py                  # today's run
    python scripts/capture_comps.py --run 20260818   # resume an earlier run
    python scripts/capture_comps.py --redo           # recapture everything
    python scripts/capture_comps.py --headless       # hide the browser window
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

from octus_tearsheet import launch, open_app, app_signed_out, dismiss_guides
from capture_tearsheet_html import goto_tearsheet, capture

import runs

TS_URL = re.compile(r"(fundamentals-v2/\d+)/tear-sheet")
# Access is per-tab: an obligor whose tear sheet is in the subscription can
# still have its Comparables tab withheld ("restricted public"). That is a
# permanent property of the listing, not a transient failure, so it is recorded
# and never retried.
RESTRICTED_RE = re.compile(r"restricted public|subscription does not include access", re.I)

# The rows Factor 1 actually scores on, plus the table's closing row. The comps
# page ends in bare numbers, so "Change in Cash excl. Other Effects" is the
# end-of-render sentinel that "Footnotes" provides on the tear sheet.
REQUIRED_ROWS = [
    "Net Leverage",
    "Pro Forma EBITDA Net Cash Interest Coverage",
    "Credit Metrics",
    "Change in Cash excl. Other Effects",
]
# Octus gives some obligors a single peer (Kedrion). That is thin, not broken —
# keep the capture and let the Comps tab disclose N rather than dropping it.
MIN_PEERS = 1
MANIFEST_FIELDS = ["requested_name", "file", "peers", "peer_names", "status", "note"]


def worklist(rd: Path) -> list[tuple[str, str, str, str]]:
    """(requested_name, file stem, findox_name, comps hint) per company.

    Mirrors stage 1's worklist but reads `comps_status` rather than `status`:
    the two are independent, and a company whose tear sheet is available may
    still have a restricted Comparables tab.
    """
    hints = runs.load_aliases()
    items = []
    for name in runs.read_companies(rd):
        h = hints.get(name, {})
        items.append((name, runs.stem_for(name, h),
                      (h.get("findox_name") or "").strip(),
                      (h.get("comps_status") or "").strip()))
    return items


def load_manifest(man: Path) -> dict[str, dict]:
    if not man.exists():
        return {}
    with man.open(newline="", encoding="utf-8") as f:
        return {r["requested_name"]: r for r in csv.DictReader(f)}


def save_manifest(man: Path, rows: dict[str, dict]) -> None:
    with man.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        for r in rows.values():
            w.writerow({k: r.get(k, "") for k in MANIFEST_FIELDS})


def goto_comps(page, name: str) -> bool:
    """Reach the tear sheet the usual way, then swap to the Comparables tab."""
    if not goto_tearsheet(page, name):
        return False
    dismiss_guides(page)
    m = TS_URL.search(page.url)
    if not m:
        return False
    page.goto(re.sub(r"/tear-sheet(\?.*)?$", "/comparables", page.url),
              wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    return "/comparables" in page.url


def peer_names(html: str) -> list[str]:
    """Company labels off the comps header row.

    Column 0 is the row-label column and column 1 is the subject, so peers are
    columns 2+. Logos carry the name in alt/title only, hence the img sweep.
    """
    m = re.search(r"<table.*?</table>", html, re.S)
    if not m:
        return []
    first_row = re.search(r"<tr.*?</tr>", m.group(0), re.S)
    if not first_row:
        return []
    out = []
    for cell in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", first_row.group(0), re.S):
        alt = re.findall(r'(?:alt|title)="([^"]+)"', cell)
        text = re.sub(r"<[^>]+>", " ", cell)
        text = re.sub(r"\s+", " ", text).strip()
        # Strip the date/currency stamp the header appends to every column.
        label = re.sub(r"\d{4}-\d{2}-\d{2}(\s*\([A-Z]{3}\))?", "", text).strip()
        if not label and alt:
            label = re.sub(r"\s*logo\s*$", "", alt[0], flags=re.I).strip()
        out.append(label)
    return [p for p in out[2:] if p]


def main() -> int:
    ap = argparse.ArgumentParser(description="Capture Comparables (peer) tables.")
    ap.add_argument("--headless", action="store_true", help="Hide the browser window.")
    ap.add_argument("--redo", action="store_true", help="Recapture even if a good capture exists.")
    ap.add_argument("--delay", type=float, default=2.5, help="Base seconds between companies.")
    runs.add_run_arg(ap)
    args = ap.parse_args()

    rd = runs.run_dir(args.run)
    print(f"Run folder: {rd}")
    items = worklist(rd)
    out_dir = runs.comps_dir(rd)
    out_dir.mkdir(parents=True, exist_ok=True)
    man = out_dir / "manifest.csv"
    rows = load_manifest(man)

    todo = []
    for name, stem, matched, hint_status in items:
        prev = rows.get(name)
        txt = out_dir / f"{stem}.txt"
        if not args.redo and prev and prev.get("status") == "ok" and txt.exists():
            print(f"  have  {name}")
            continue
        if not args.redo and (prev or {}).get("status") == "no-access":
            print(f"  skip  {name} (no-access; --redo to re-check)")
            continue
        if not args.redo and prev is None and hint_status == "no-access":
            # Known restricted from an earlier run — record it here so this
            # run's manifest is self-contained, and don't burn a search.
            rows[name] = {"requested_name": name, "file": "", "peers": "0",
                          "peer_names": "", "status": "no-access",
                          "note": "Comparables restricted per aliases.csv; --redo to re-check."}
            print(f"  skip  {name} (comps no-access per aliases.csv)")
            continue
        todo.append((name, stem, matched))
    if rows:
        save_manifest(man, rows)
    if not todo:
        print("Nothing to do — every company already has a comps capture. (--redo to refresh.)")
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

        ok = 0
        for i, (name, stem, matched) in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {name} ...", flush=True)
            status, note, peers = "error", "", []
            try:
                reached = goto_comps(page, name)
                if not reached and matched and matched.lower() != name.lower():
                    print(f"   retrying under FinDox name: {matched}", flush=True)
                    open_app(page)
                    reached = goto_comps(page, matched)
                if reached:
                    html, text = capture(page)
                    peers = peer_names(html)
                    missing = [r for r in REQUIRED_ROWS if r.lower() not in text.lower()]
                    if RESTRICTED_RE.search(text):
                        status = "no-access"
                        note = "Comparables tab restricted for this obligor."
                        runs.record_alias(name, matched or name, stem,
                                          comps_status="no-access")
                    elif missing or len(peers) < MIN_PEERS:
                        status = "bad-capture"
                        note = f"peers={len(peers)}, missing rows: {missing}"
                    else:
                        (out_dir / f"{stem}.html").write_text(html, encoding="utf-8")
                        (out_dir / f"{stem}.txt").write_text(text, encoding="utf-8")
                        status = "ok"
                        ok += 1
                else:
                    status = "not-reached"
                    note = f"comps tab not reached (last URL {page.url[:60]})"
            except Exception as e:
                note = str(e)[:200]
            print(f"   {status:<12} {len(peers)} peers  {note}")
            rows[name] = {"requested_name": name,
                          "file": f"{stem}.txt" if status == "ok" else "",
                          "peers": str(len(peers)),
                          "peer_names": "; ".join(peers),
                          "status": status, "note": note}
            save_manifest(man, rows)   # crash-safe: manifest current after every company
            if i < len(todo):
                open_app(page)
                time.sleep(args.delay + random.uniform(0, 1.5))

        print(f"\nDone: {ok}/{len(todo)} captured into {out_dir}\\")
        ctx.close()
        return 0 if ok == len(todo) else 1


if __name__ == "__main__":
    sys.exit(main())
