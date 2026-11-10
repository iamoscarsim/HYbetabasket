#!/usr/bin/env python3
"""
Parse a captured Comparables page and place the subject against its peers.

Stage 1c (capture_comps.py) saves the Octus peer table; this module turns it
into the numbers Factor 1 is scored on — peer median, quartile boundaries, the
subject's rank, and which anchor band that placement implies.

Only ratio rows are used. The peer columns report in mixed currencies (an
airline set carries CAD and BRL alongside USD), so absolute rows like Revenue
and Distributable FCF are not comparable across columns; leverage and coverage
are, being ratios.

Direction matters: for leverage, lower is better; for coverage, higher is
better. `placement()` takes that from the metric definition rather than
guessing, so a low coverage figure is never mistaken for a good one.

Thin peer sets are not silently treated as equivalent to full ones. Quartiles
need at least MIN_FOR_QUARTILES peers to mean anything, so below that the
placement degrades to median-only (bands 2-4) and says so in `basis`.
"""

from __future__ import annotations

import re
import statistics as st
from pathlib import Path

# Rows Factor 1 scores on. (label, lower_is_better)
CREDIT_METRICS = [
    ("Net Leverage", True),
    ("Total First Lien Debt Net Leverage", True),
    ("Pro Forma EBITDA Net Cash Interest Coverage", False),
    ("Pro Forma EBITDA Net Cash Interest Coverage (incl. CAPEX)", False),
]
# The two the anchors name explicitly ("top-quartile vs. peers on leverage and
# coverage") — these drive the base score; the other two are context.
SCORING_METRICS = ["Net Leverage", "Pro Forma EBITDA Net Cash Interest Coverage"]

MIN_FOR_QUARTILES = 4
# Width of the "in line with peer median" band, as a fraction of the median.
# The rubric names quartiles for 5 and 1 but gives no width for "in line", so
# this is a stated parameter rather than something implied by the text.
MEDIAN_BAND = 0.10


def _raw_cells(row_html: str) -> list[str]:
    return re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row_html, re.S)


def _text(cell_html: str) -> str:
    t = re.sub(r"<[^>]+>", " ", cell_html)
    t = re.sub(r"&amp;", "&", t)
    return re.sub(r"\s+", " ", t).strip()


def _cells(row_html: str) -> list[str]:
    return [_text(c) for c in _raw_cells(row_html)]


def _header_names(row_html: str) -> list[str]:
    """Column labels. A header cell carries the reporting date *and* — for some
    companies — a logo instead of a name, so the date has to come off before
    falling back to the image's alt text, or the fallback never fires and the
    column comes back blank.
    """
    names = []
    for c in _raw_cells(row_html):
        label = re.sub(r"\d{4}-\d{2}-\d{2}(\s*\([A-Z]{3}\))?", "", _text(c)).strip()
        if not label:
            alt = re.findall(r'(?:alt|title)="([^"]+)"', c)
            if alt:
                label = alt[0]
        names.append(re.sub(r"\s*logo\s*$", "", label, flags=re.I).strip())
    return names


def _num(cell: str) -> float | None:
    """'8.79x' -> 8.79, '(0.02)x' -> -0.02, '-' / 'NM' -> None."""
    s = cell.strip()
    if not s or s in {"-", "—", "NM", "n/a", "N/A"}:
        return None
    neg = s.startswith("(") and ")" in s
    s = re.sub(r"[(),x%]", "", s).strip()
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def parse(html: str) -> dict:
    """-> {'subject': str, 'peers': [str], 'metrics': {label: {'subject': v,
    'peers': [v, ...]}}}

    Values stay positional rather than keyed by company name: two columns can
    carry the same label (or none at all, when a logo fails to resolve), and a
    name-keyed dict would silently overwrite one with the other.
    """
    m = re.search(r"<table.*?</table>", html, re.S)
    if not m:
        return {"subject": "", "peers": [], "metrics": {}}
    rows = re.findall(r"<tr.*?</tr>", m.group(0), re.S)
    if not rows:
        return {"subject": "", "peers": [], "metrics": {}}

    names = _header_names(rows[0])
    subject = names[1] if len(names) > 1 else ""
    peers = names[2:]

    metrics: dict[str, dict] = {}
    wanted = {label for label, _ in CREDIT_METRICS}
    for r in rows[1:]:
        c = _cells(r)
        if not c or c[0] not in wanted or len(c) < 2:
            continue
        vals = [_num(x) for x in c[1:]]
        metrics[c[0]] = {"subject": vals[0] if vals else None,
                         "peers": vals[1:1 + len(peers)]}
    return {"subject": subject, "peers": peers, "metrics": metrics}


def placement(subject: float | None, peer_values: list[float | None],
              lower_is_better: bool) -> dict:
    """Where the subject sits in its peer distribution, and the band that implies.

    Returns median/q_best/q_worst/rank/n/band/basis. `band` is the anchor score
    the placement alone implies (before the anchor-5 / anchor-1 conjunction
    checks and the +/-1 qualifier adjustment the rubric applies on top).
    """
    peers = sorted(v for v in peer_values if v is not None)
    n = len(peers)
    if subject is None or n == 0:
        return {"median": None, "q_best": None, "q_worst": None, "rank": None,
                "n": n, "band": None, "basis": "no peer data"}

    median = st.median(peers)
    better = (lambda a, b: a < b) if lower_is_better else (lambda a, b: a > b)
    # Rank among subject + peers, 1 = best.
    ordered = sorted(peers + [subject], reverse=not lower_is_better)
    rank = ordered.index(subject) + 1

    if n < MIN_FOR_QUARTILES:
        if abs(subject - median) <= abs(median) * MEDIAN_BAND:
            band = 3
        else:
            band = 4 if better(subject, median) else 2
        return {"median": median, "q_best": None, "q_worst": None, "rank": rank,
                "n": n, "band": band,
                "basis": f"median only (n={n} < {MIN_FOR_QUARTILES}, quartiles not meaningful)"}

    lo, hi = st.quantiles(peers, n=4)[0], st.quantiles(peers, n=4)[2]
    q_best, q_worst = (lo, hi) if lower_is_better else (hi, lo)
    if better(subject, q_best) or subject == q_best:
        band = 5
    elif better(q_worst, subject) or subject == q_worst:
        band = 1
    elif abs(subject - median) <= abs(median) * MEDIAN_BAND:
        band = 3
    else:
        band = 4 if better(subject, median) else 2
    return {"median": median, "q_best": q_best, "q_worst": q_worst, "rank": rank,
            "n": n, "band": band, "basis": f"quartiles (n={n})"}


def summarise(html: str) -> dict:
    """Parsed table plus placement for each scoring metric."""
    p = parse(html)
    out = {"subject": p["subject"], "peers": p["peers"],
           "metrics": p["metrics"], "placements": {}}
    lower = dict(CREDIT_METRICS)
    for label in SCORING_METRICS:
        row = p["metrics"].get(label)
        if not row:
            continue
        out["placements"][label] = placement(row["subject"], row["peers"], lower[label])
        out["placements"][label]["subject"] = row["subject"]
    return out


def base_band(placements: dict) -> int | None:
    """Base score from the two scoring metrics.

    Average, then round down when they disagree — "take the lower score" in the
    rubric governs a subject sitting *between two anchors*, not two metrics
    pointing in opposite directions. Taking the minimum instead would let one
    weak metric erase a strong one: an obligor better than median on leverage
    and bottom-quartile on coverage is a 2, not a 1.
    """
    bands = [p["band"] for p in placements.values() if p.get("band") is not None]
    if not bands:
        return None
    return int(sum(bands) / len(bands))   # int() floors: 2.5 -> 2


def load(path: Path) -> dict:
    return summarise(Path(path).read_text(encoding="utf-8"))
