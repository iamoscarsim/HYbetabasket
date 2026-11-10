#!/usr/bin/env python3
"""
Mapping stage: confirm how each name in a run resolves in Octus search, WITHOUT
opening any tear sheet.

For every name in the run's companies.txt (or --only "A,B"), types it into the
top search bar, opens the Fundamentals tab, and records the visible
"NAME | ENTITY" dropdown rows. Nothing is clicked into and nothing is saved
except runs/<date>/name_probe.csv, so a probe is cheap and leaves the capture
manifest untouched.

    python scripts/probe_names.py                    # today's run
    python scripts/probe_names.py --run 20261014
    python scripts/probe_names.py --only "GCI LLC,Cheniere Equity Partners"
    python scripts/probe_names.py --extra "CQP Holdco,GCI Liberty"   # extra terms

Result columns: requested_name, term, rows (top dropdown rows, ' ;; '-joined),
match (exact | contains | alias-only | none). 'alias-only' = rows exist but none
contains the query text (Octus alias search, e.g. IHO Verwaltung -> Schaeffler).
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time

from playwright.sync_api import sync_playwright

from octus_tearsheet import (_type_search, app_signed_out, dismiss_guides,
                             dismiss_no_access, launch, open_app)
import runs

FIELDS = ["requested_name", "term", "rows", "match"]

_ROWS_JS = r"""
() => {
  // A result row renders as three leaf elements: NAME / Public|Private /
  // "| ENTITY". Rebuild "NAME | ENTITY [type]" from the entity leaf backwards.
  const leaves = [...document.querySelectorAll('*')].filter(e => {
    if (e.children.length) return false;
    const t = (e.innerText || '').trim(), b = e.getBoundingClientRect();
    return t && t.length < 140 && b.height > 0 && b.top > 100 && b.top < 800;
  }).map(e => e.innerText.trim());
  const out = [];
  leaves.forEach((t, i) => {
    if (!t.startsWith('|') || i < 2) return;
    const typ = /^(Public|Private)$/i.test(leaves[i - 1]) ? leaves[i - 1] : '';
    const name = typ ? leaves[i - 2] : leaves[i - 1];
    const row = name + ' ' + t + (typ ? ' [' + typ + ']' : '');
    if (!out.includes(row)) out.push(row);
  });
  return out;
}
"""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def probe(page, term: str) -> list[str]:
    import re as _re
    if not _type_search(page, term):
        open_app(page)
        return []
    fund = page.get_by_role("tab", name=_re.compile("Fundamentals", _re.I))
    try:
        fund.first.wait_for(state="visible", timeout=12000)
        fund.first.click(timeout=5000)
    except Exception:
        return []
    rows: list[str] = []
    deadline = time.time() + 9
    while time.time() < deadline:
        dismiss_no_access(page)
        try:
            rows = page.evaluate(_ROWS_JS)
        except Exception:
            rows = []
        if rows:
            page.wait_for_timeout(700)      # let the list settle, then re-read
            try:
                rows = page.evaluate(_ROWS_JS)
            except Exception:
                pass
            break
        page.wait_for_timeout(400)
    return rows


def classify(term: str, rows: list[str]) -> str:
    if not rows:
        return "none"
    t = _norm(term)
    heads = [_norm(r.split("|")[0]) for r in rows]
    if any(h == t for h in heads):
        return "exact"
    if any(t in h or h in t for h in heads if h):
        return "contains"
    return "alias-only"


_SUFFIX = re.compile(r"(inc|corp|corporation|co|company|llc|lp|l p|ltd|plc|sa|ag|"
                     r"holdings?|holdco|group|international|intl|the)\.?", re.I)


def variants(term: str) -> list[str]:
    """Truncations/permutations to try when the exact term finds nothing:
    legal suffixes dropped, then the first two words, then the first word."""
    base = re.sub(r"\([^)]*\)", " ", term)
    base = re.sub(r"[^\w&' ]+", " ", base)
    core = " ".join(_SUFFIX.sub(" ", base).split())
    words = core.split()
    cands = [core, " ".join(words[:2]), words[0] if words else ""]
    seen, out = {term.lower()}, []
    for c in cands:
        if len(c) >= 3 and c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    runs.add_run_arg(ap)
    ap.add_argument("--only", help="Comma-separated names to probe.")
    ap.add_argument("--extra", help="Comma-separated extra search terms to probe as well.")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    rd = runs.run_dir(args.run)
    names = runs.read_companies(rd)
    if args.only:
        want = {s.strip().lower() for s in args.only.split(",") if s.strip()}
        names = [n for n in names if n.lower() in want]
    terms = [(n, n) for n in names]
    # the Octus-side name from aliases.csv is probed too when it differs
    hints = runs.load_aliases()
    for n in names:
        fx = (hints.get(n, {}).get("findox_name") or "").strip()
        if fx and fx.lower() != n.lower():
            terms.append((n, fx))
    for x in (args.extra or "").split(","):
        if x.strip():
            terms.append(("(extra)", x.strip()))

    out = rd / "name_probe.csv"
    done: dict[tuple[str, str], dict] = {}
    if out.exists():
        with out.open(newline="", encoding="utf-8") as f:
            done = {(r["requested_name"], r["term"]): r for r in csv.DictReader(f)}

    def save():
        with out.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(done.values())

    todo = [(n, t) for n, t in terms if (n, t) not in done]
    print(f"probing {len(todo)} terms ({len(terms) - len(todo)} already in {out.name})", flush=True)
    t0 = time.time()
    with sync_playwright() as p:
        ctx = launch(p, headless=args.headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        open_app(page)
        if app_signed_out(page):
            print("Not signed in. Run: python scripts/octus_tearsheet.py login")
            ctx.close()
            return 1
        for i, (name, term) in enumerate(todo, 1):
            rows = probe(page, term)
            m = classify(term, rows)
            done[(name, term)] = {"requested_name": name, "term": term,
                                  "rows": " ;; ".join(rows[:8]), "match": m}
            save()
            top = rows[0] if rows else "-"
            print(f"[{i}/{len(todo)}] {term!r:42} {m:10} {top[:70]}  ({time.time()-t0:.0f}s)", flush=True)
            open_app(page)
            if m == "none":
                for v in variants(term):
                    vrows = probe(page, v)
                    vm = classify(v, vrows)
                    open_app(page)
                    if vrows:
                        done[(name, v)] = {"requested_name": name, "term": v,
                                           "rows": " ;; ".join(vrows[:8]),
                                           "match": "variant-" + vm}
                        save()
                        print(f"        variant {v!r:34} {vm:10} {vrows[0][:70]}", flush=True)
                        break
        ctx.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
