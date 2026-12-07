#!/usr/bin/env python3
"""
Stage 3 (deterministic half): build HY_Scorecard.xlsx from the factor JSONs.

Inputs:  runs/<YYYYMMDD>/scorecards/factors/<stem>.json  (one per company,
         produced by the LLM scoring pass — a one-line company description,
         8 factor scores with source-tagged evidence + confidence tags,
         post-tear-sheet events)
         runs/<YYYYMMDD>/companies.txt                   (optional CUSIPs:
         "Company | CUSIP" lines feed the Bloomberg YTW column)
Output:  runs/<YYYYMMDD>/scorecards/HY_Scorecard.xlsx    (ONE deliverable:
         Tab 1 ranked scorecard matrix, Tab 2 Method disclosures,
         Tab 3 Sources — every web citation as a live hyperlink)

The scorecard covers exactly the run it is built in — every factor JSON in that
run's folder, nothing from any other run.

The sheet is the model, not a printout of one: the Method tab weight cells are
the input, a visible weights row on the Scorecard reads them, and every
composite is one SUMPRODUCT of that row with the eight score cells. Tier reads
the composite; YTW is a Bloomberg BDP call fed by the CUSIP cell; two summary
rows (notional-weighted portfolio + simple average) aggregate the scored
block. Python computes the same composite only for sorting and the console
printout.

Every claim carries its source
------------------------------
Evidence is a LIST of points, each tagged with where it came from::

    "macro_sensitivity": {"score": 2, "confidence": "M", "evidence": [
      {"text": "~$7.1B of $29.4B gross debt is SOFR-based term debt",
       "src": "1P", "section": "Cap Structure"},
      {"text": "Fitch expects a 2026 operating loss on fuel", "src": "web",
       "publisher": "Fitch Ratings", "date": "2026-05-14",
       "url": "https://www.fitchratings.com/..."}]}

Each point renders into the evidence cell with a compact marker — ``[1P·Cap
Structure]`` for the tear sheet, ``[W3]`` for the third web source cited for
that company — and the Sources tab carries the numbered web sources as live
hyperlinks, de-duplicated, with the factors that cite each one. Excel allows
exactly one hyperlink per cell, so this is the only way the evidence prose
stays readable AND every URL stays one click away.

A web point with no URL is the rubric's "uncited web claim": it renders as
``[W?]``, is listed under the company's Sources block as uncited, and makes the
build exit non-zero — visible, never silently counted as evidence.

Legacy factor JSONs whose ``evidence`` is a plain string still build (the
string renders verbatim, untagged) and are reported on the console.

Usage
-----
    python scripts/build_scorecard.py                 # today's run
    python scripts/build_scorecard.py --run 20260725  # an earlier run
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import comps_stats
import runs

# Rubric base weights (sector overlay matrix was never built — disclosed on
# the Method tab). Short label = column header; full label lives on Method.
FACTORS = [
    ("financial_metrics",      "Financial Metrics vs. Peers",   "Fin Metrics", 0.25),
    ("business_defensibility", "Business Defensibility / Moat", "Moat",        0.18),
    ("ai_disruption",          "AI Disruption",                 "AI",          0.12),
    ("macro_sensitivity",      "Macro Sensitivity",             "Macro",       0.12),
    ("industry_micro",         "Industry / Micro",              "Industry",    0.10),
    ("regulatory_policy",      "Regulatory & Policy",           "Reg/Policy",  0.10),
    ("concentration",          "Concentration",                 "Conc.",       0.08),
    ("esg_event_governance",   "ESG / Event / Governance",      "ESG/Gov",     0.05),
]
NF = len(FACTORS)

TIERS = [  # (floor, name, portfolio read)
    (4.25, "Very Defensive", "Core hold; resilient across most stress paths"),
    (3.75, "Defensive",      "Hold; monitor secondary factors"),
    (3.00, "Moderate",       "Watch; specific weaknesses to track"),
    (2.25, "Elevated",       "Reduce / hedge; multiple stress points"),
    (1.00, "High Risk",      "Exit candidate; structural fragility"),
]

# Scorecard layout: verdict block, then the 8 score columns as one contiguous
# heatmap block, then the 8 evidence columns, then Notes. The description sits
# next to the company name, inside the frozen block, so "what does this
# business actually do" stays on screen while the factor detail scrolls.
COL_COMPANY, COL_DESC, COL_CUSIP, COL_FILING, COL_NOTIONAL = 1, 2, 3, 4, 5
COL_YTW, COL_COMPOSITE, COL_TIER, COL_OVERRIDE, COL_READ = 6, 7, 8, 9, 10
FIRST_SCORE = 11
FIRST_EVID = FIRST_SCORE + NF
COL_NOTES = FIRST_EVID + NF
WROW, HDR = 3, 4                        # weights row sits above the header
FIRST_DATA = HDR + 1


def score_col(i: int) -> str:
    return get_column_letter(FIRST_SCORE + i)


def not_scored(rd: Path) -> list[tuple[str, str, str]]:
    """Companies this run asked for but could not score, read from the run's
    own capture manifest — never carried over from another run.

    `no-access` means the tear sheet exists in FinDox but isn't in the
    subscription; the other failure statuses mean the capture never landed.
    Either way the name belongs on the deliverable as an explicit gap rather
    than silently missing from it.
    """
    man = runs.capture_dir(rd) / "manifest.csv"
    if not man.exists():
        return []
    why = {
        "no-access": ("not scored — no access",
                      "Tear sheet exists but is not included in the current "
                      "Octus subscription"),
        "not-reached": ("not scored — not reached",
                        "Tear sheet page was never reached for this name"),
        "bad-capture": ("not scored — bad capture",
                        "Page reached but the capture failed its sanity checks"),
        "error": ("not scored — capture error", "Capture failed; see manifest note"),
        "not-in-octus": ("not scored — not in Octus",
                         "No Fundamentals or Companies match in Octus search"),
        "no-fundamentals": ("not scored — no tear sheet",
                            "Octus has a company page but no Fundamentals tear sheet"),
    }
    out = []
    scored = {p.stem for p in runs.factors_dir(rd).glob("*.json")}
    # A capture can legitimately exist without a factor JSON of its own when it
    # is the *source sheet* for another row: Parkland stopped reporting after
    # Sunoco acquired it, so the Parkland holding is scored off Sunoco's tear
    # sheet and Sunoco is captured but never scored separately. Those stems are
    # covered, not missing — flagging them would invite exactly the duplicate
    # scoring the arrangement exists to avoid.
    scored_names: set[str] = set()
    for p in runs.factors_dir(rd).glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            src = d.get("exposure", {}).get("scored_from_stem")
        except Exception:
            continue
        if src:
            scored.add(str(src))
            # The row IS scored (off another sheet), so a failed capture of its
            # own page is not a gap: Plaquemines, restricted in Octus, is
            # scored off the Venture Global parent sheet.
            scored_names.add(str(d.get("company", "")).strip())
    with man.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            name = (r.get("requested_name") or "").strip()
            if not name:
                continue
            status = (r.get("status") or "").strip()
            hit = why.get(status)
            if hit and name in scored_names:
                continue
            if hit:
                note = (r.get("note") or "").strip()
                out.append((name, hit[0], f"{hit[1]}{'. ' + note if note else ''}"))
                continue
            # A clean capture that never produced a factor JSON is the quieter
            # gap: the capture manifest says "ok", so nothing above catches it,
            # and the company would otherwise vanish from the deliverable
            # entirely rather than appearing as a gap.
            stem = (r.get("file") or "").strip()
            stem = stem[:-4] if stem.endswith(".txt") else stem
            if status == "ok" and stem and stem not in scored:
                out.append((name, "not scored — no factor JSON",
                            "Captured and converted cleanly, but the scoring "
                            "pass produced no factor JSON for this name"))
    return out


GAP_CUSIPS: dict[str, str] = {}


def read_gap_cusips(rd: Path) -> dict[str, str]:
    """requested_name -> CUSIP from every "Name | CUSIP" line in the run's
    companies.txt, including lines commented out because the name was not
    reached (runs.read_cusips skips those, but a not-scored row still wants
    its CUSIP)."""
    f = rd / "companies.txt"
    out: dict[str, str] = {}
    if not f.exists():
        return out
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip().lstrip("#").strip()
        if ": " in line.split("|")[0]:
            line = line.split(": ", 1)[1]
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2 and parts[0] and len(parts[1]) == 9:
            out[parts[0]] = parts[1]
    return out


def tier_for(composite: float) -> tuple[str, str]:
    for floor, name, read in TIERS:
        if composite >= floor:
            return name, read
    return "High Risk", TIERS[-1][2]


# ----------------------------------------------------------------------------
# Evidence points — every claim carries where it came from
# ----------------------------------------------------------------------------
SRC_1P = {"1p", "1-pager", "one-pager", "tearsheet", "tear sheet", "tear-sheet"}
SRC_WEB = {"web", "url", "search", "internet"}


def norm_point(p) -> dict:
    """One evidence point, normalized to {text, src, ...}.

    A bare string is legacy (pre-sourcing factor JSONs) and stays untagged. A
    point with no ``src`` is read from its own shape — a url or publisher means
    web, anything else means the tear sheet — so a missing key never silently
    relabels a web claim as a 1-pager fact.
    """
    if isinstance(p, str):
        return {"text": p.strip(), "src": "legacy"}
    if not isinstance(p, dict):
        return {"text": str(p).strip(), "src": "legacy"}
    text = str(p.get("text") or "").strip()
    raw = str(p.get("src") or p.get("source") or "").strip().lower()
    url = str(p.get("url") or "").strip()
    pub = str(p.get("publisher") or "").strip()
    if raw in SRC_WEB or (not raw and (url or pub)):
        return {"text": text, "src": "web", "publisher": pub,
                "date": str(p.get("date") or "").strip(), "url": url}
    return {"text": text, "src": "1P",
            "section": str(p.get("section") or "").strip()}


def points(raw) -> list[dict]:
    """Normalize an evidence field — list of points, or a legacy string."""
    if raw is None:
        return []
    if isinstance(raw, str):
        return [norm_point(raw)] if raw.strip() else []
    if isinstance(raw, dict):
        raw = [raw]
    return [q for q in (norm_point(p) for p in raw) if q["text"]]


def render_points(pts: list[dict], conf: str = "") -> str:
    """Evidence prose with each claim's source marker appended to it."""
    out = []
    for p in pts:
        t = p["text"].strip()
        marker = p.get("_marker", "")
        if marker:
            out.append(f"{t.rstrip(' .;,')} [{marker}].")
        elif t:
            out.append(t if t.endswith((".", "!", "?")) else t + ".")
    body = " ".join(out)
    return f"({conf}) {body}" if conf and body else body


def collect_sources(row: dict) -> None:
    """Number the row's web sources W1..Wn and stamp every point's marker.

    Numbering follows first appearance walking the factors in rubric order,
    then the override rationale, then post-tear-sheet events, then notes — so
    the same JSON always produces the same W numbers. Sources are de-duplicated
    on URL, and a source cited by two factors keeps one number and one row on
    the Sources tab, listing both.
    """
    seen: dict[str, dict] = {}
    row["sources"], row["uncited"] = [], []

    def walk(pts: list[dict], where: str) -> None:
        for p in pts:
            if p["src"] == "1P":
                sec = p.get("section", "")
                p["_marker"] = f"1P·{sec}" if sec else "1P"
                continue
            if p["src"] != "web":
                continue                       # legacy string — no marker
            url = p.get("url", "")
            if not url:                        # uncited web claim
                p["_marker"] = "W?"
                row["uncited"].append({"text": p["text"],
                                       "publisher": p.get("publisher", ""),
                                       "date": p.get("date", ""),
                                       "cited_in": where})
                continue
            key = url.rstrip("/").lower()
            s = seen.get(key)
            if s is None:
                s = {"n": len(row["sources"]) + 1,
                     "publisher": p.get("publisher", ""),
                     "date": p.get("date", ""), "url": url, "cited_in": []}
                seen[key] = s
                row["sources"].append(s)
            if where not in s["cited_in"]:
                s["cited_in"].append(where)
            p["_marker"] = f"W{s['n']}"

    for k, _, short, _ in FACTORS:
        walk(row["ev"][k], short)
    walk(row["override_pts"], "Maturity override")
    walk(row["events_pts"], "Post-tear-sheet")
    walk(row["notes_pts"], "Notes")


# Fin Metrics is set by formula from the tear sheet's own printed numbers, not
# by the scorer. Why (2026-10-15): the same company re-scored on a byte-identical
# tear sheet got different Fin Metrics scores across runs (Kinetik: coverage
# re-derived as 4.7x in one run and 2.8x in another), because each scorer
# re-adjusted EBITDA its own way. The formula below reproduces the scorers'
# average judgment across 173 issuers (within 1 point for 99%, no net bias)
# while giving the same answer every time.
#
# Three grades, each 1–5, from the LTM (last) column of the tear-sheet tables.
# ONLY that column (2026-12-07): a blank LTM cell is MISSING, never filled from
# an older column. The old "last numeric cell" lookup silently fell back to the
# prior full year when Octus had not yet populated LTM — Allison's Nov-2026
# coverage read FY2025 interest (pre-Dana-deal debt) as 10.3x and scored a
# fortress 5; the real LTM was 6.7x. Missing EBITDA / interest / FCF => the
# formula stands down and the scorer's score is kept, flagged. Missing net
# leverage => leverage is left out (no fortress possible), flagged.
#   leverage  = Net Leverage:  ≤3x 5 · ≤4x 4 · ≤5x 3 · ≤6.5x 2 · above 1
#                              (net cash = 5)
#   coverage  = Reported EBITDA (Mgmt) ÷ Cash Interest — reported, not
#               adjusted, so add-backs cannot flatter it — rubric bands:
#               ≥4x 5 · ≥3x 4 · ≥2x 3 · ≥1.5x 2 · below 1
#   cash flow = GAAP FCF (CFO − Gross CAPEX): positive 4 · zero/negative 2
# Score = the average of the three, rounded DOWN (the rubric's "take the lower
# between two anchors"). A 5 needs a fortress balance sheet on all three:
# net leverage ≤1.5x AND coverage ≥8x AND positive FCF.
COVERAGE_BANDS = [(4.0, 5), (3.0, 4), (2.0, 3), (1.5, 2)]
LEVERAGE_BANDS = [(3.0, 5), (4.0, 4), (5.0, 3), (6.5, 2)]
FORTRESS_LEV, FORTRESS_COV = 1.5, 8.0


def band(value: float, bands, higher_is_better: bool) -> int:
    for edge, score in bands:
        if (value >= edge) if higher_is_better else (value <= edge):
            return score
    return 1


def table_num(cell: str) -> float | None:
    s = cell.strip().replace(",", "").rstrip("x%")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def ltm(md: str, row_name: str) -> float | None:
    """The LTM (last) cell of a tear-sheet table row, or None when the row is
    absent or that cell is blank ("-"). Never reads an earlier column."""
    prefix = f"| {row_name} |"
    for line in md.splitlines():
        if line.startswith(prefix):
            cells = line.strip().strip("|").split("|")[1:]
            return table_num(cells[-1]) if cells else None
    return None


FIN_INPUTS = {"Net Leverage": "net leverage",
              "Reported EBITDA (Mgmt)": "reported EBITDA",
              "Cash Interest": "cash interest",
              "GAAP FCF (CFO - Gross CAPEX)": "GAAP FCF"}


def fin_missing(md: str) -> list[str]:
    """Formula inputs whose LTM cell is blank or whose row is absent."""
    return [label for row, label in FIN_INPUTS.items() if ltm(md, row) is None]


def fin_formula(md: str) -> dict | None:
    """Fin Metrics score + its inputs from a tear-sheet md, or None when
    EBITDA, interest or FCF is missing from the LTM column (the scorer's own
    score then stands, flagged — see fin_missing())."""
    lev = ltm(md, "Net Leverage")
    rep = ltm(md, "Reported EBITDA (Mgmt)")
    interest = ltm(md, "Cash Interest")
    fcf = ltm(md, "GAAP FCF (CFO - Gross CAPEX)")
    if rep is None or interest is None or fcf is None:
        return None
    cov = rep / abs(interest) if interest else None      # None = no interest
    g_cov = 5 if cov is None else band(cov, COVERAGE_BANDS, True)
    if lev is None:
        g_lev = g_cov                                      # sit leverage out
    else:
        g_lev = 5 if lev < 0 else band(lev, LEVERAGE_BANDS, False)
    g_fcf = 4 if fcf > 0 else 2
    fortress = (lev is not None and lev <= FORTRESS_LEV and fcf > 0
                and (cov is None or cov >= FORTRESS_COV))
    score = 5 if fortress else (g_lev + g_cov + g_fcf) // 3
    return {"score": score, "lev": lev, "cov": cov, "fcf": fcf,
            "grades": (g_lev, g_cov, g_fcf), "fortress": fortress}


def fin_point(f: dict) -> dict:
    """The formula's workings as a tear-sheet evidence point."""
    lev = ("MISSING (LTM blank on tear sheet; left out)" if f["lev"] is None
           else f"{f['lev']:.2f}x")
    cov = "no cash interest" if f["cov"] is None else f"{f['cov']:.2f}x"
    g = f["grades"]
    how = ("fortress rule: leverage ≤1.5x, coverage ≥8x, FCF positive"
           if f["fortress"] else
           f"average of grades {g[0]}/{g[1]}/{g[2]} rounded down")
    return {"text": f"Formula score {f['score']} ({how}): net leverage {lev} "
                    f"(grade {g[0]}), reported EBITDA / cash interest {cov} "
                    f"(grade {g[1]}), LTM GAAP FCF {f['fcf']:,.1f}m "
                    f"(grade {g[2]})",
            "src": "1P", "section": "Fin Summary"}


STALE_DAYS = 183          # two quarters


def stale_warnings(rows: list[dict], run_id: str) -> list[str]:
    """Flag rows whose filing date basis is more than two quarters behind the
    run — the trigger for the README's stale-filing-basis investigation.

    A row that already carries an exposure note has been investigated, so it
    is not re-flagged. Semi-annual reporters trip this legitimately; the flag
    asks for a look, it does not assert a defect.
    """
    try:
        asof_run = datetime.strptime(run_id, "%Y%m%d")
    except ValueError:
        return []
    out = []
    for r in rows:
        d = r["d"]
        if (d.get("exposure") or {}).get("note"):
            continue
        try:
            basis = datetime.strptime(d.get("data_as_of", "").strip(), "%b-%d-%Y")
        except ValueError:
            continue
        days = (asof_run - basis).days
        if days > STALE_DAYS:
            out.append(f"{d.get('company', '?')}: filing date basis "
                       f"{d['data_as_of']} is {days // 30} months behind the "
                       "run — check whether the issuer still reports (see "
                       "README, Stale filing basis)")
    return out


def load_rows(factors_dir: Path) -> tuple[list[dict], list[str], list[str]]:
    rows, problems, warnings = [], [], []
    for f in sorted(factors_dir.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            problems.append(f"{f.name}: unreadable JSON ({e})")
            continue
        missing = [k for k, _, _, _ in FACTORS if k not in d.get("factors", {})]
        if missing:
            problems.append(f"{f.name}: missing factors {missing}")
            continue
        bad = [k for k, _, _, _ in FACTORS
               if not isinstance(d["factors"][k].get("score"), int)
               or not 1 <= d["factors"][k]["score"] <= 5]
        if bad:
            problems.append(f"{f.name}: scores out of range for {bad}")
            continue

        # Fin Metrics: replace the scorer's score with the formula's. The
        # scorer's own evidence stays, under a label, as context.
        name = d.get("company", f.name)
        # A row scored off another obligor's sheet reads that sheet's tables.
        md_stem = str(d.get("exposure", {}).get("scored_from_stem") or f.stem)
        md_path = factors_dir.parent.parent / "md" / f"{md_stem}.md"
        fm = d["factors"]["financial_metrics"]
        md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
        formula = fin_formula(md_text) if md_text else None
        missing = fin_missing(md_text) if md_text else ["tear sheet md"]
        if formula is None:
            warnings.append(f"{name}: Fin Metrics formula inputs missing from "
                            f"the tear sheet LTM column ({', '.join(missing)}) "
                            f"— scorer's score {fm['score']} kept")
            old = points(fm.get("evidence"))
            fm["evidence"] = [{"text": "Formula not applied: LTM "
                               f"{', '.join(missing)} blank on the tear sheet; "
                               f"scorer's score {fm['score']} kept.",
                               "src": "1P", "section": "Fin Summary"}] + old
        else:
            if missing:
                warnings.append(f"{name}: LTM {', '.join(missing)} blank on the "
                                "tear sheet — left out of the Fin Metrics formula")
            scorer = fm["score"]
            fm["score"] = formula["score"]
            fm["confidence"] = "H"
            old = points(fm.get("evidence"))
            if old:
                old[0] = {**old[0], "text": f"Scorer's notes (scored {scorer}): "
                                            f"{old[0]['text']}"}
            fm["evidence"] = [fin_point(formula)] + old

        raw = round(sum(d["factors"][k]["score"] * w
                        for k, _, _, w in FACTORS), 2)
        overridden = bool(d.get("override", {}).get("triggered"))
        composite = min(raw, 2.50) if overridden else raw
        tier, read = tier_for(composite)

        # Successor-obligor rows (see README "Stale filing basis"): the row
        # keeps the name of the exposure, and the Portfolio read leads with
        # what actually stands behind it.
        note = str((d.get("exposure") or {}).get("note") or "").strip()
        if note:
            read = f"{note} {read}"

        row = {"d": d, "composite": composite, "tier": tier, "read": read,
               "overridden": overridden, "cusip": "",
               "ev": {k: points(d["factors"][k].get("evidence"))
                      for k, _, _, _ in FACTORS},
               "override_pts": points(d.get("override", {}).get("rationale")),
               "events_pts": points(d.get("post_tearsheet_events")),
               "notes_pts": points(d.get("notes"))}
        collect_sources(row)

        # Notes: the material stuff first, then the override's own reasoning
        # (it caps the composite — its justification belongs on the sheet,
        # sourced like everything else), then commentary.
        row["notes"] = " ".join(x for x in [
            (f"Post-tear-sheet: {render_points(row['events_pts'])}"
             if row["events_pts"] else ""),
            (f"Maturity override ({'YES' if overridden else 'no'}): "
             f"{render_points(row['override_pts'])}"
             if row["override_pts"] else ""),
            (f"Composite before maturity-override cap: {raw:.2f}."
             if overridden and raw > 2.50 else ""),
            render_points(row["notes_pts"]),
        ] if x).strip()

        if not str(d.get("description") or "").strip():
            warnings.append(f"{name}: no company description in the factor JSON")
        if row["uncited"]:
            warnings.append(f"{name}: {len(row['uncited'])} uncited web claim(s) "
                            f"— rendered [W?] and flagged on the Sources tab")
        legacy = sum(1 for k, _, _, _ in FACTORS
                     for p in row["ev"][k] if p["src"] == "legacy")
        if legacy:
            warnings.append(f"{name}: {legacy} legacy untagged evidence "
                            "string(s) — pre-sourcing factor JSON")
        rows.append(row)
    rows.sort(key=lambda r: r["composite"], reverse=True)
    return rows, problems, warnings


def attach_cusips(rows: list[dict], rd: Path) -> None:
    """Fill row['cusip'] from the run's companies.txt ("Name | CUSIP" lines),
    matching by the stable file stem first, then by name."""
    by_name = runs.read_cusips(rd)
    if not by_name:
        return
    aliases = runs.load_aliases()
    by_stem = {runs.stem_for(n, aliases.get(n)): c for n, c in by_name.items()}
    fold = {n.lower(): c for n, c in by_name.items()}
    for r in rows:
        d = r["d"]
        r["cusip"] = (by_stem.get(d.get("stem", ""))
                      or fold.get(d.get("company", "").lower())
                      or fold.get(d.get("findox_name", "").lower(), ""))


# ----------------------------------------------------------------------------
# Styling
# ----------------------------------------------------------------------------
NAVY = "1F3864"
HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Calibri", size=10)
BOLD = Font(name="Calibri", size=10, bold=True)
TITLE_FONT = Font(name="Calibri", size=13, bold=True, color=NAVY)
SUB_FONT = Font(name="Calibri", size=9, italic=True, color="595959")
WEIGHT_FONT = Font(name="Calibri", size=9, italic=True, color="595959")
LINK_FONT = Font(name="Calibri", size=10, color="0563C1", underline="single")


def solid(hex_: str) -> PatternFill:
    """Fill with BOTH fg and bg color set: conditional-format dxf fills render
    from the bg color in Excel, so a fg-only fill silently shows no color."""
    return PatternFill(start_color=hex_, end_color=hex_, fill_type="solid")


HEADER_FILL = solid(NAVY)
BAND_FILL = solid("F2F2F2")
WEIGHT_FILL = solid("EDEDED")
TIER_FILL = {
    "Very Defensive": solid("C6EFCE"),
    "Defensive":      solid("E2EFDA"),
    "Moderate":       solid("FFF2CC"),
    "Elevated":       solid("FCE4D6"),
    "High Risk":      solid("FFC7CE"),
}
# Same restrained palette for the 1-5 factor score cells (5 = most defensive).
SCORE_FILL = {5: solid("C6EFCE"), 4: solid("E2EFDA"), 3: solid("FFF2CC"),
              2: solid("FCE4D6"), 1: solid("FFC7CE")}
SUMMARY_FILL = solid("D9E1F2")
OVERRIDE_FILL = solid("FFD966")
# Finance-convention input cells: yellow fill, blue bold figures.
INPUT_FILL = solid("FFF2CC")
INPUT_FONT = Font(name="Calibri", size=10, bold=True, color="0070C0")
THIN = Border(*[Side(style="thin", color="D9D9D9")] * 4)
MEDIUM_TOP = Border(top=Side(style="medium", color=NAVY),
                    left=Side(style="thin", color="D9D9D9"),
                    right=Side(style="thin", color="D9D9D9"),
                    bottom=Side(style="thin", color="D9D9D9"))
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center")


# ----------------------------------------------------------------------------
# Cell formulas — the model lives in the sheet, not in Python.
# ----------------------------------------------------------------------------
def composite_formula(r: int) -> str:
    """One SUMPRODUCT of the visible weights row with the row's scores,
    capped at 2.50 when the Maturity override column reads YES."""
    a, b = score_col(0), score_col(NF - 1)
    cap = f'IF(${get_column_letter(COL_OVERRIDE)}{r}="YES",2.5,5)'
    return (f"=ROUND(MIN(SUMPRODUCT({a}${WROW}:{b}${WROW},{a}{r}:{b}{r}),"
            f"{cap}),2)")


def tier_formula(ref: str) -> str:
    parts = f'IF({ref}>=2.25,"Elevated","High Risk")'
    for floor, name, _ in reversed(TIERS[:-2]):
        parts = f'IF({ref}>={floor},"{name}",{parts})'
    return f'=IF({ref}="","",{parts})'


def ytw_formula(r: int) -> str:
    cusip = f"${get_column_letter(COL_CUSIP)}{r}"
    return f'=IF({cusip}="","",BDP("/cusip/"&{cusip},"YLD_YTW_MID"))'


# ----------------------------------------------------------------------------
# Method tab
# ----------------------------------------------------------------------------
def build_method(m) -> dict[str, int]:
    """Write the Method tab — methodology only, identical for every run
    (run-specific results live on the Scorecard tab) — and return
    {factor_key: row} of the weight cells the Scorecard weights row reads."""
    m.column_dimensions["A"].width = 36
    m.column_dimensions["B"].width = 13
    m.column_dimensions["C"].width = 80
    m.sheet_view.showGridLines = False

    def put(row_, col, v, font=BODY_FONT, wrap=False):
        cell = m.cell(row=row_, column=col, value=v)
        cell.font = font
        if wrap:
            cell.alignment = WRAP
        return cell

    def section(row_, title):
        for c in range(1, 4):
            m.cell(row=row_, column=c).fill = HEADER_FILL
        m.cell(row=row_, column=1, value=title).font = HEADER_FONT
        m.row_dimensions[row_].height = 16
        return row_ + 1

    def entry(row_, label, text):
        put(row_, 1, label, BOLD)
        put(row_, 3, text, wrap=True)
        return row_ + 1

    put(1, 1, "Method & Assumptions", TITLE_FONT)
    put(2, 1, "Methodology only — identical for every run. Run-specific "
              "results (rankings, dates, not-scored names) live on the "
              "Scorecard tab.", SUB_FONT)

    i = section(4, "1 · SCORING APPROACH")
    i = entry(i, "Pipeline in one line",
              "Octus tear sheet (sole authority for hard financials) + the "
              "obligor's Octus Comparables table + a fixed web protocol → "
              "one independent scoring pass per company against the rubric's "
              "1–5 anchors → all arithmetic lives in this workbook's "
              "formulas, weighted by the input cells on this tab.")
    i = entry(i, "Anchor-based, name-by-name",
              "Eight factors scored 1–5 against the rubric's anchor "
              "definitions (HY_Defensibility_Rubric.md), each company "
              "independently — never against the other names on the list. "
              "Between anchors the lower score is taken unless hard data "
              "supports the higher.")
    i = entry(i, "Peer relativity",
              "Only Fin Metrics has a peer-relative element. Octus publishes "
              "a peer set per obligor on its Comparables tab; that table is "
              "captured every run and reproduced in full on the Comps tab — "
              "peer names, their leverage and coverage, the peer median, and "
              "where the obligor ranks. Subject and peers come off one grid "
              "on identical metric definitions, so the comparison is "
              "like-for-like. No external peer universe is constructed and "
              "names on this list are never compared to each other.")
    i = entry(i, "Comps are reference, not an input",
              "Scores are NOT computed from the peer medians. Each factor is "
              "the anchor match described above; the Comps tab exists so the "
              "peer context behind a score is visible instead of inferred. "
              "So a score and its peer median can disagree, and where they "
              "do the anchors governed. Two reasons to read the medians with "
              "care: Octus's peer sets are industry-defined and mix rating "
              "qualities (Delta and United sit in American Airlines' set "
              "beside post-restructuring Latin American carriers), and peer "
              "counts run from nine down to one — any median drawn from "
              "fewer than four peers is marked 'thin' on the Comps tab.")
    i = entry(i, "Web search",
              "Identical five-query protocol per company — (1) rating "
              "actions; (2) refinancing / new debt / tenders; (3) regulatory "
              "& litigation; (4) AI exposure; (5) sponsor / ownership / "
              "governance — plus a sweep for credit events after the filing "
              "date basis. A web fact counts only with source + date cited "
              "in the evidence cell, lifts confidence to (M) at best, and "
              "never overrides a tear-sheet table.")
    i = entry(i, "Source tags — every claim",
              "Each claim inside an evidence cell ends with where it came "
              "from. [1P·section] = the Octus tear sheet, naming the section "
              "it was read from (e.g. [1P·Cap Structure]); [W#] = the "
              "numbered web source on the Sources tab, where the live link, "
              "publisher and date sit; [W?] = a web claim with no URL, which "
              "does NOT count as evidence per the rubric and is flagged amber "
              "on the Sources tab. Excel allows one hyperlink per cell, so "
              "the links live on their own tab rather than inside the prose — "
              "a source cited by two factors keeps one number and one row.")
    i = entry(i, "Company description",
              "The 'What it does' column: one factual line per issuer, "
              "condensed by the scoring pass from the tear sheet's own "
              "business description — 1-pager sourced throughout, never web, "
              "so it needs no marker.")
    i = entry(i, "Filing date basis",
              "Octus's own 'Data as of' stamp on each tear sheet — the "
              "balance-sheet date of the latest filing in its tables, not "
              "the date the sheet was written. Events after the stamp go to "
              "Notes as 'Post-tear-sheet:', never silently into scores.")

    i = section(i + 1, "2 · THE EIGHT FACTORS — WHAT & BASIS")
    put(i, 1, "Factor", BOLD)
    c = put(i, 2, "Typical tag", BOLD)
    c.alignment = CENTER
    put(i, 3, "What is assessed · how it is scored", BOLD)
    i += 1
    guide = {
        "financial_metrics": ("(H)",
            "What (rubric): balance-sheet strength and cash-generation "
            "quality relative to the sub-industry peer set — the core HY "
            "default discriminator. How: set by FORMULA from the tear "
            "sheet's printed LTM numbers, so the same tear sheet always "
            "gives the same score. Three grades: net leverage (≤3x 5, ≤4x 4, "
            "≤5x 3, ≤6.5x 2, above 1; net cash 5); reported EBITDA ÷ cash "
            "interest, reported so add-backs cannot flatter it (≥4x 5, ≥3x "
            "4, ≥2x 3, ≥1.5x 2, below 1); GAAP FCF (positive 4, negative 2). "
            "Score = average of the three, rounded down; a 5 needs net "
            "leverage ≤1.5x, coverage ≥8x and positive FCF. Only the LTM "
            "column is read: a blank LTM cell is treated as missing, never "
            "filled from an older column — missing EBITDA, interest or FCF "
            "keeps the scorer's score (flagged); missing net leverage is left "
            "out of the average (flagged). The evidence "
            "cell shows the inputs and grades, then the scorer's own notes "
            "as context. No web input. Tag: (H) — every input is a table "
            "value."),
        "business_defensibility": ("(M)",
            "What (rubric): durability of cash flows through the cycle — "
            "pricing power, switching costs, market position, "
            "contract/backlog visibility. How: the tear sheet's business "
            "description and Strengths/Weaknesses narrative, tested against "
            "the margin history in the tables (did margins hold through "
            "prior soft periods?) and any contracted-revenue or backlog "
            "disclosures; web only corroborates market position. Anchors: "
            "5 = entrenched position, strong pricing power, high switching "
            "costs or long-dated contracted revenue, proven margin "
            "resilience; 4 = defensible share, some pricing power, "
            "recurring revenue; 3 = competitive but not dominant, margins "
            "move with the cycle but recover; 2 = commoditized, little "
            "pricing power, exposed to share loss, margins compress hard; "
            "1 = price-taker in a structurally declining market. Tag: (M) — "
            "narrative plus table-verifiable margins."),
        "ai_disruption": ("(L)",
            "What (rubric): structural exposure of the revenue base to "
            "AI-driven displacement — or, conversely, AI as a tailwind. "
            "Base weight 12%; the rubric pins ~20% for Tech/Media in the "
            "sector overlay, which was never built (disclosed above). How: "
            "judge the business model described in the tear sheet against "
            "the anchor ladder, informed by the dedicated AI web search "
            "(query family 4); tear sheets rarely address AI, so this is "
            "mostly reasoned inference. Anchors: 5 = structurally insulated "
            "(physical assets, regulated footprint, essential service) or "
            "AI is a net tailwind; 4 = largely insulated, coherent "
            "AI-adoption plan; 3 = mixed — parts of revenue automatable, "
            "offset by defensible segments, execution-dependent; 2 = a "
            "material revenue share sits in tasks AI can credibly automate "
            "or disintermediate, adaptation uncertain; 1 = existential — "
            "core revenue in the path of fast-maturing substitution with "
            "no viable pivot. Tag: (L) — inference; (M) at best with a "
            "cited source."),
        "macro_sensitivity": ("(M)",
            "What (rubric): exposure of BOTH top line and refinancing cost "
            "to rates, cyclicality, demand elasticity and FX. How: demand "
            "character from the business description; revenue/EBITDA swings "
            "across the reported periods (hard tables); rate sensitivity "
            "from the capital-structure table — fixed-vs-floating mix and "
            "maturity dates; FX from the geographic mix. Anchors: 5 = "
            "non-cyclical demand, inelastic pricing, fixed long-dated debt, "
            "negligible FX; 4 = modestly cyclical, mostly fixed-rate; 3 = "
            "revenue tracks the cycle, some floating exposure, refi cost "
            "moves with spreads; 2 = highly cyclical or discretionary "
            "demand, significant floating exposure; 1 = deeply cyclical "
            "first-to-cut demand plus floating/near-term refi and unhedged "
            "FX — top line and funding cost whipsaw together. Tag: (M) — "
            "narrative demand read on (H) capital-structure data."),
        "industry_micro": ("(M)",
            "What (rubric): sector-level supply-demand, structure and "
            "input-cost dynamics INDEPENDENT of issuer execution — the "
            "sector's weather, where Moat is this company's umbrella. How: "
            "industry commentary in the tear sheet, sector trends visible "
            "in its data, and sector news surfaced by the web protocol "
            "(cited). Anchors: 5 = growing end-market, rational supply, "
            "favorable input costs, high entry barriers; 4 = "
            "stable-to-growing demand, disciplined supply; 3 = mature, "
            "roughly balanced supply-demand; 2 = softening demand or "
            "oversupply, rising input costs, intensifying competition; 1 = "
            "secular decline, chronic oversupply or price wars, low "
            "barriers inviting entrants. Tag: (M)."),
        "regulatory_policy": ("(M)",
            "What (rubric): federal and state regulatory and policy "
            "exposure — reimbursement, permitting, licensing, rate cases, "
            "tariffs, legislative risk. Base weight 10%; the rubric pins "
            "~20% for Healthcare/Utilities in the unbuilt overlay. How: the "
            "sector's inherent regulatory footprint from the business "
            "description plus web query family 3 (regulatory & litigation) "
            "for active items — cited source + date or it doesn't count. "
            "Anchors: 5 = light-touch sector or policy tailwind (subsidies, "
            "protected franchise); 4 = regulated but predictable, no "
            "material adverse changes on the horizon; 3 = meaningful "
            "footprint with normal-course uncertainty (pending rate cases, "
            "routine rulemaking), no binary threats; 2 = active adverse "
            "initiatives with credible earnings impact; 1 = pending action "
            "that could impair the model outright — franchise loss, "
            "mandated pricing, permitting denial. Tag: (M)/(L)."),
        "concentration": ("(H)",
            "What (rubric): single-point-of-failure exposure across four "
            "axes — customers, suppliers, geography, product. How: the tear "
            "sheet's concentration disclosures — top-customer revenue "
            "share, segment and geography splits, supplier notes — hard "
            "data where printed, business description otherwise. Anchors: "
            "5 = highly diversified, loss of any single relationship "
            "absorbable; 4 = largest single exposure modest; 3 = one or two "
            "sizeable dependencies (e.g. top customer 15–25% of revenue) "
            "with offsets such as long contracts; 2 = a single customer, "
            "supplier, plant or product drives a large share — its loss "
            "would materially impair the credit; 1 = existential dependency "
            "on one node; its failure likely triggers default. Tag: "
            "(H)/(M) — hard where the sheet prints the split."),
        "esg_event_governance": ("(M)",
            "What (rubric): tail-risk overlay — sponsor behavior, "
            "governance quality, litigation, environmental liability, "
            "headline/event risk. How: the tear sheet's Key Events and the "
            "sponsor distributions/dividends visible in the cash-flow "
            "tables, plus web query families 3 and 5 (litigation; "
            "sponsor/ownership/governance), cited. Anchors: 5 = aligned "
            "sponsor/management, transparent reporting, no material "
            "litigation or environmental liability, low event risk; 4 = "
            "minor issues at most, shareholder actions balanced against "
            "creditors; 3 = concerns worth monitoring — aggressive sponsor, "
            "related-party items, moderate litigation; 2 = "
            "creditor-unfriendly history, material litigation or aggressive "
            "financial policy; 1 = governance failures, fraud/restatement "
            "risk, major unresolved litigation, or a sponsor prone to "
            "value-extractive actions. Tag: (M)."),
    }
    for k, label, short, _ in FACTORS:
        tag, txt = guide[k]
        put(i, 1, f"{label}  [{short}]")
        c = put(i, 2, tag)
        c.alignment = CENTER
        put(i, 3, txt, wrap=True)
        i += 1

    i = section(i + 1, "3 · THE MODEL — LIVE IN THE SHEET")
    i = entry(i, "Weights",
              "The yellow cells below are THE model input. The Scorecard's "
              "gray weights row reads them cell-for-cell; edit one and every "
              "composite recomputes (rows do not re-sort). Flat base weights "
              "for all names — the rubric's sector overlay matrix was never "
              "built, so the neutral vector is disclosed rather than "
              "partially applied.")
    put(i, 1, "Factor  [column code]", BOLD)
    put(i, 2, "Weight", BOLD).alignment = CENTER
    i += 1
    wrow: dict[str, int] = {}
    for idx, (k, label, short, w) in enumerate(FACTORS):
        put(i, 1, f"{label}  [{short}]")
        c = put(i, 2, w, INPUT_FONT)
        c.fill = INPUT_FILL
        c.border = THIN
        c.number_format = "0%"
        c.alignment = CENTER
        if idx == 0:
            put(i, 3, "◀ INPUT — edit the yellow cells to re-weight the "
                      "whole model", SUB_FONT)
        wrow[k] = i
        i += 1
    put(i, 1, "Total", BOLD)
    tc = put(i, 2, f"=SUM(B{wrow[FACTORS[0][0]]}:B{i - 1})", BOLD)
    tc.number_format = "0%"
    tc.alignment = CENTER
    i += 1
    i = entry(i + 1, "Composite",
              'ROUND(MIN(SUMPRODUCT(weights row, scores), IF(Maturity '
              'override="YES", 2.50, 5)), 2) — the gray weights row times '
              "the row's eight scores, capped at 2.50 only when the "
              "override fires. Every number on the Scorecard can be "
              "re-derived cell by cell.")
    i = entry(i, "Maturity override",
              "The rubric's one hard override: a large maturity inside 18 "
              "months against weak liquidity and an uncertain refinancing "
              "window caps the composite at 2.50 (Elevated or worse) — "
              "refinancing reality must not be averaged away by strong soft "
              "factors. YES shows amber on the Scorecard; the pre-cap "
              "composite is noted in Notes.")
    put(i, 1, "Tier bands", BOLD)
    put(i, 3, "Tier is a formula over the composite, mapped on:", wrap=True)
    i += 1
    prev_floor = None
    for floor, name, read in TIERS:
        hi = "5.00" if prev_floor is None else f"{prev_floor - 0.01:.2f}"
        prev_floor = floor
        put(i, 1, name).fill = TIER_FILL[name]
        put(i, 2, f"{floor:.2f}–{hi}").alignment = CENTER
        put(i, 3, read)
        i += 1

    i = section(i + 1, "4 · MARKET DATA COLUMNS")
    i = entry(i, "CUSIP",
              "Handed over with the run's company list ('Company | CUSIP' "
              "lines in companies.txt); blank where not provided.")
    i = entry(i, "Yield to Worst",
              'Formula: =IF(CUSIP="","",BDP("/cusip/"&CUSIP,"YLD_YTW_MID")) '
              "— Bloomberg mid-market YTW keyed by the /cusip/ prefix (no "
              "yellow-key ambiguity). Populates only with a running "
              "Bloomberg terminal + Excel add-in (#NAME? without one); a "
              "blank CUSIP leaves the cell blank by design.")
    i = entry(i, "Notional & summary rows",
              "Notional is keyed in manually, one consistent unit ($MM "
              "suggested). Portfolio (notional-wtd) = SUMPRODUCT(notional, "
              "x) / SUM(notional) — names without a notional drop out, and "
              "weighted YTW counts only resolved Bloomberg values. Simple "
              "average = unweighted mean of every scored name.")

    i = section(i + 1, "5 · COLOR LEGEND")
    i = entry(i, "Scores & composite",
              "Score cells carry the 1–5 scale below. The Composite column is "
              "shaded on that SAME 1–5 scale — a continuous blend between the "
              "colors below, so 3.7 and 3.1 are visibly different rather than "
              "sharing one tier bucket. The scale is pinned to fixed values "
              "(1 = weakest color, 3 = middle, 5 = strongest), never to the "
              "run's own min/max, so a composite of 3.72 looks identical in "
              "every run. Tier keeps its own band colors. All conditional "
              "formatting — edits recolor themselves.")
    for v in (5, 4, 3, 2, 1):
        c = put(i, 1, v)
        c.fill = SCORE_FILL[v]
        c.alignment = CENTER
        put(i, 2, {5: "Strongest", 4: "Strong", 3: "Middling",
                   2: "Weak", 1: "Weakest"}[v])
        i += 1
    i = entry(i, "Evidence cells",
              "Each evidence cell mirrors the color of its paired factor "
              "score, so a score + evidence pair reads as one unit. The "
              "leading (H)/(M)/(L) tag grades the sourcing as text: (H) hard "
              "tear-sheet tables · (M) tear-sheet narrative or cited web "
              "fact · (L) inference. Each claim then closes with its own "
              "source marker — [1P·section] or [W#] — resolved on the "
              "Sources tab.")
    c = put(i, 1, "YES")
    c.fill = OVERRIDE_FILL
    c.alignment = CENTER
    put(i, 2, "Maturity override armed")
    i += 1

    i = section(i + 1, "6 · SCOPE & CAVEATS")
    i = entry(i, "Inputs",
              "Octus/FinDox Fundamentals 1-pagers, captured as on-screen "
              "HTML and converted to text — the sole authority for hard "
              "financials (leverage, coverage, liquidity, maturities, "
              "concentration) — plus the fixed web protocol for soft "
              "factors and post-tear-sheet events. Every one of them is "
              "listed on the Sources tab: the tear sheet links to this run's "
              "own captured markdown, each web source to its URL.")
    i = entry(i, "Stale filing basis / successor obligors",
              "A filing date basis more than two quarters behind the run is "
              "investigated before scoring, not accepted. Where the issuer "
              "stopped reporting because it was acquired or taken private, "
              "the SUCCESSOR obligor is what the holder is exposed to and so "
              "is what gets scored: the row keeps the name of the exposure, "
              "the Portfolio read leads with the succession, the filing date "
              "basis is the successor's, and the Sources tab links the sheet "
              "actually scored. Where no successor sheet is available the "
              "stale score is kept and labelled as such — never left to look "
              "comparable.")
    i = entry(i, "Not-scored rule",
              "A name the run asked for but could not score appears on the "
              "Scorecard as an explicit 'not scored — reason' row "
              "(no-access / not-reached / bad-capture / error), read from "
              "the run's own capture manifest — never silently missing.")
    i = entry(i, "Caveats",
              "Tear-sheet + targeted-web assessment, not full diligence. "
              "Weights and anchors are the rubric's starting calibration, "
              "not empirically fitted.")
    return wrow


# ----------------------------------------------------------------------------
# Sources tab — where the [W#] markers land
# ----------------------------------------------------------------------------
def short_url(url: str, limit: int = 72) -> str:
    """Readable link text: drop the scheme, trim the tail if it's very long."""
    s = url.split("://", 1)[-1]
    return s if len(s) <= limit else s[:limit - 1] + "…"


def build_sources(s, rows: list[dict], run_id: str) -> None:
    """One block per company: the tear sheet it was scored from, then every web
    source as a numbered live hyperlink with the factors citing it.

    This tab exists because Excel allows exactly one hyperlink per cell — an
    evidence cell citing three sources cannot hold three live links, so the
    prose keeps compact [W#] markers and the URLs live here, one per row.
    """
    s.sheet_view.showGridLines = False
    widths = {"A": 8, "B": 30, "C": 13, "D": 30, "E": 78}
    for col, w in widths.items():
        s.column_dimensions[col].width = w

    s["A1"] = "Sources"
    s["A1"].font = TITLE_FONT
    s["A2"] = ("Every claim in an evidence cell carries a marker: [1P·section] "
               "= the Octus tear sheet, [W#] = the numbered web source below, "
               "[W?] = a web claim with no URL (uncited — see Method, "
               "section 1). Links are live; publisher + date stay alongside so "
               "a dead link is still traceable.")
    s["A2"].font = SUB_FONT
    s["A2"].alignment = WRAP
    s.row_dimensions[2].height = 28

    i = 4
    for row in rows:
        d = row["d"]
        for c in range(1, 6):
            s.cell(row=i, column=c).fill = SUMMARY_FILL
        c = s.cell(row=i, column=1, value=d.get("company", ""))
        c.font = Font(name="Calibri", size=11, bold=True, color=NAVY)
        i += 1

        for col, h in enumerate(["#", "Source", "Date", "Cited in", "Link"], 1):
            cell = s.cell(row=i, column=col, value=h)
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.border = THIN
            cell.alignment = Alignment(horizontal="center" if col == 1 else "left",
                                       vertical="center")
        i += 1

        # The tear sheet itself — the source behind every [1P] marker, linked
        # to the run's own markdown so a number can be checked against the page.
        exposure = d.get("exposure") or {}
        stem = str(exposure.get("scored_from_stem") or d.get("stem", ""))
        label = "Octus / FinDox Fundamentals tear sheet"
        if exposure.get("scored_from"):
            label += f" — {exposure['scored_from']} (successor obligor)"
        s.cell(row=i, column=1, value="1P").font = BOLD
        s.cell(row=i, column=1).alignment = CENTER
        s.cell(row=i, column=2, value=label).font = BODY_FONT
        s.cell(row=i, column=3, value=d.get("data_as_of", "")).font = BODY_FONT
        s.cell(row=i, column=3).alignment = CENTER
        s.cell(row=i, column=4, value="all factors").font = BODY_FONT
        link = s.cell(row=i, column=5, value=f"runs/{run_id}/md/{stem}.md")
        if stem:
            # Stems carry spaces ("American Airlines_octus_tearsheet") — a
            # relative hyperlink has to be percent-encoded to resolve.
            link.hyperlink = quote(f"../md/{stem}.md")
            link.font = LINK_FONT
        else:
            link.font = BODY_FONT
        for c_ in range(1, 6):
            s.cell(row=i, column=c_).border = THIN
        i += 1

        for src in row["sources"]:
            s.cell(row=i, column=1, value=f"W{src['n']}").font = BOLD
            s.cell(row=i, column=1).alignment = CENTER
            s.cell(row=i, column=2, value=src["publisher"] or "—").font = BODY_FONT
            s.cell(row=i, column=3, value=src["date"]).font = BODY_FONT
            s.cell(row=i, column=3).alignment = CENTER
            cited = s.cell(row=i, column=4, value=", ".join(src["cited_in"]))
            cited.font = BODY_FONT
            cited.alignment = WRAP
            link = s.cell(row=i, column=5, value=short_url(src["url"]))
            link.hyperlink = src["url"]
            link.font = LINK_FONT
            for c_ in range(1, 6):
                s.cell(row=i, column=c_).border = THIN
            i += 1

        for u in row["uncited"]:
            for c_ in range(1, 6):
                s.cell(row=i, column=c_).fill = OVERRIDE_FILL
                s.cell(row=i, column=c_).border = THIN
            s.cell(row=i, column=1, value="W?").font = BOLD
            s.cell(row=i, column=1).alignment = CENTER
            s.cell(row=i, column=2,
                   value=u["publisher"] or "—").font = BODY_FONT
            s.cell(row=i, column=3, value=u["date"]).font = BODY_FONT
            s.cell(row=i, column=3).alignment = CENTER
            s.cell(row=i, column=4, value=u["cited_in"]).font = BODY_FONT
            warn = s.cell(row=i, column=5,
                          value="NO URL — uncited web claim; does not count as "
                                "evidence per the rubric")
            warn.font = BODY_FONT
            warn.alignment = WRAP
            i += 1

        if not row["sources"] and not row["uncited"]:
            c = s.cell(row=i, column=2,
                       value="No web sources cited — scored from the tear "
                             "sheet alone.")
            c.font = SUB_FONT
            for c_ in range(1, 6):
                s.cell(row=i, column=c_).border = THIN
            i += 1
        i += 1                                  # blank row between companies


# ----------------------------------------------------------------------------
# Scorecard tab
# ----------------------------------------------------------------------------
COMPS_METRICS = [
    ("Net Leverage", "Net leverage", True),
    ("Total First Lien Debt Net Leverage", "1L net leverage", True),
    ("Pro Forma EBITDA Net Cash Interest Coverage", "Coverage", False),
    ("Pro Forma EBITDA Net Cash Interest Coverage (incl. CAPEX)", "Cov. incl. capex", False),
]
# Below this many peers a median says more about the sample than the obligor,
# so the block says so rather than presenting the figure as a benchmark.
THIN_PEERS = 4


def build_comps(s, rows: list[dict], comps_dir: Path) -> None:
    """One block per company: its Octus peer set, the peers' credit metrics,
    the peer median, and where the obligor sits.

    Reference only — Factor 1 is scored against the rubric's anchors, not
    against these medians (see the rubric's Factor 1 note). The tab exists so
    the peer context behind a score is visible instead of inferred.

    Only ratio rows appear. Peer columns report in mixed currencies — an
    airline set carries CAD and BRL beside USD — so absolute figures like
    revenue and FCF are not comparable across a row, while leverage and
    coverage are.
    """
    s.sheet_view.showGridLines = False
    widths = {"A": 34, "B": 15, "C": 16, "D": 15, "E": 17, "F": 26}
    for col, w in widths.items():
        s.column_dimensions[col].width = w

    s["A1"] = "Comparables"
    s["A1"].font = TITLE_FONT
    s["A2"] = ("The Octus Comparables peer set for each obligor, as published. "
               "Subject and peers come off one table on identical metric "
               "definitions, so the comparison is like-for-like. Ratios only: "
               "peers report in mixed currencies, so absolute figures would "
               "not be comparable. Peer counts vary — N is stated on every "
               "median, and a median drawn from fewer than "
               f"{THIN_PEERS} peers is marked thin.")
    s["A2"].font = SUB_FONT
    s["A2"].alignment = WRAP
    s.row_dimensions[2].height = 40

    i = 4
    for row in rows:
        d = row["d"]
        company = d.get("company", "")
        # Follow the same source sheet the scores came from: the Parkland
        # holding is scored off Sunoco's tear sheet, so its peer set has to be
        # Sunoco's too — Parkland's own table would put one company's peers
        # beside another company's scores.
        exposure = d.get("exposure") or {}
        stem = str(exposure.get("scored_from_stem") or d.get("stem", ""))
        html = comps_dir / f"{stem}.html"

        for c in range(1, 7):
            s.cell(row=i, column=c).fill = SUMMARY_FILL
        c = s.cell(row=i, column=1, value=company)
        c.font = Font(name="Calibri", size=11, bold=True, color=NAVY)

        if not html.exists():
            note = s.cell(row=i, column=2,
                          value="No Comparables table captured for this obligor.")
            note.font = SUB_FONT
            i += 2
            continue

        summary = comps_stats.summarise(html.read_text(encoding="utf-8"))
        parsed = summary["metrics"]
        peers = summary["peers"]
        s.cell(row=i, column=6, value=f"{len(peers)} peers").font = SUB_FONT
        i += 1

        headers = ["Company"] + [label for _, label, _ in COMPS_METRICS] + ["Note"]
        for col, h in enumerate(headers, 1):
            cell = s.cell(row=i, column=col, value=h)
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.border = THIN
            cell.alignment = Alignment(horizontal="left" if col == 1 else "center",
                                       vertical="center")
        i += 1

        def metric_cell(r: int, col: int, val, bold: bool = False) -> None:
            cell = s.cell(row=r, column=col,
                          value=(round(val, 2) if isinstance(val, (int, float)) else "—"))
            cell.font = BOLD if bold else BODY_FONT
            cell.border = THIN
            cell.alignment = CENTER
            if isinstance(val, (int, float)):
                cell.number_format = '0.00"x"'

        # The obligor first, banded so it reads apart from its peers.
        subj = s.cell(row=i, column=1, value=summary["subject"] or company)
        subj.font = BOLD
        subj.border = THIN
        subj.fill = BAND_FILL
        for col, (key, _, _) in enumerate(COMPS_METRICS, 2):
            metric_cell(i, col, (parsed.get(key) or {}).get("subject"), bold=True)
            s.cell(row=i, column=col).fill = BAND_FILL
        s.cell(row=i, column=6, value="subject").font = SUB_FONT
        s.cell(row=i, column=6).fill = BAND_FILL
        i += 1

        for pi, peer in enumerate(peers):
            cell = s.cell(row=i, column=1, value=peer or "(unnamed column)")
            cell.font = BODY_FONT
            cell.border = THIN
            for col, (key, _, _) in enumerate(COMPS_METRICS, 2):
                vals = (parsed.get(key) or {}).get("peers") or []
                metric_cell(i, col, vals[pi] if pi < len(vals) else None)
            i += 1

        # Median row, then where the obligor ranks on the two metrics the
        # rubric's anchors name.
        med = s.cell(row=i, column=1, value="Peer median")
        med.font = BOLD
        med.border = THIN
        thin_note = ""
        for col, (key, _, lower) in enumerate(COMPS_METRICS, 2):
            vals = (parsed.get(key) or {}).get("peers") or []
            pl = comps_stats.placement((parsed.get(key) or {}).get("subject"), vals, lower)
            metric_cell(i, col, pl["median"], bold=True)
            if pl["n"] and pl["n"] < THIN_PEERS:
                thin_note = f"thin: n={pl['n']}"
        s.cell(row=i, column=6, value=thin_note or "").font = SUB_FONT
        i += 1

        ranks = []
        for key, label, lower in COMPS_METRICS[:1] + COMPS_METRICS[2:3]:
            vals = (parsed.get(key) or {}).get("peers") or []
            pl = comps_stats.placement((parsed.get(key) or {}).get("subject"), vals, lower)
            if pl["rank"]:
                ranks.append(f"{label}: {pl['rank']} of {pl['n'] + 1}")
        if ranks:
            r = s.cell(row=i, column=1, value="Subject rank (1 = strongest)")
            r.font = SUB_FONT
            rc = s.cell(row=i, column=2, value="; ".join(ranks))
            rc.font = SUB_FONT
            rc.alignment = Alignment(horizontal="left", vertical="center")
            i += 1
        i += 1


def build_xlsx(rows: list[dict], gaps: list[tuple[str, str, str]],
               out_xlsx: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Scorecard"
    # Method is written first so the weights row can reference its cells by
    # row; it still appears as the second tab.
    wrow = build_method(wb.create_sheet("Method"))
    build_comps(wb.create_sheet("Comps"), rows, runs.comps_dir(out_xlsx.parent.parent))
    build_sources(wb.create_sheet("Sources"), rows, out_xlsx.parent.parent.name)

    # Sort chronologically, not alphabetically ("Sep-30-2025" < "Jun-30-2026").
    def as_key(s: str):
        try:
            return datetime.strptime(s.strip(), "%b-%d-%Y")
        except Exception:
            return datetime.max
    dates = sorted({r["d"].get("data_as_of", "") for r in rows if r["d"].get("data_as_of")},
                   key=as_key)
    ws["A1"] = "High-Yield Portfolio Defensibility Scorecard"
    ws["A1"].font = TITLE_FONT
    ws["A2"] = (f"Run {out_xlsx.parent.parent.name}  |  built {date.today():%Y-%m-%d}"
                f"  |  filing date basis {dates[0]} – {dates[-1]}  |  scored per "
                "HY Defensibility Rubric (anchors, name-by-name) — see Method tab")
    ws["A2"].font = SUB_FONT

    headers = ["Company", "What it does", "CUSIP", "Filing date basis",
               "Notional", "YTW", "Composite", "Tier", "Maturity override",
               "Portfolio read"]
    headers += [short for _, _, short, _ in FACTORS]
    headers += [f"{short} — evidence" for _, _, short, _ in FACTORS]
    headers += ["Notes"]

    # Weights row — the gray input strip the composite SUMPRODUCT reads.
    ws.cell(row=WROW, column=COL_READ,
            value="Factor weights (inputs on Method tab) →").font = WEIGHT_FONT
    ws.cell(row=WROW, column=COL_READ).alignment = Alignment(
        horizontal="right", vertical="center")
    for i, (k, _, _, _) in enumerate(FACTORS):
        cell = ws.cell(row=WROW, column=FIRST_SCORE + i,
                       value=f"=Method!$B${wrow[k]}")
        cell.font = WEIGHT_FONT
        cell.fill = WEIGHT_FILL
        cell.number_format = "0%"
        cell.alignment = CENTER
        cell.border = THIN

    for c, h in enumerate(headers, 1):
        cell = ws.cell(row=HDR, column=c, value=h)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center",
                                   horizontal="center" if c > 1 else "left")
        cell.border = THIN

    r = HDR
    for i, row in enumerate(rows):
        r += 1
        d = row["d"]
        band = BAND_FILL if i % 2 else None
        vals = [d["company"], d.get("description", ""), row["cusip"],
                d.get("data_as_of", ""),
                None,                              # Notional — keyed manually
                ytw_formula(r), composite_formula(r),
                tier_formula(f"${get_column_letter(COL_COMPOSITE)}{r}"),
                "YES" if row["overridden"] else "no",
                row["read"]]
        vals += [d["factors"][k]["score"] for k, _, _, _ in FACTORS]
        vals += [render_points(row["ev"][k],
                               d["factors"][k].get("confidence", "?"))
                 for k, _, _, _ in FACTORS]
        vals += [row["notes"]]

        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.font = BODY_FONT
            cell.border = THIN
            if band:
                cell.fill = band
            if c == COL_COMPANY:
                cell.font = BOLD
                cell.alignment = WRAP
            elif c == COL_OVERRIDE:
                cell.alignment = CENTER
                if row["overridden"]:
                    cell.fill = OVERRIDE_FILL
                    cell.font = BOLD
            elif c in (COL_CUSIP, COL_FILING, COL_TIER):
                cell.alignment = CENTER
            elif c == COL_NOTIONAL:
                cell.number_format = "#,##0"
            elif c == COL_YTW:
                cell.number_format = "0.00"
                cell.alignment = CENTER
            elif c == COL_COMPOSITE:
                cell.font = BOLD
                cell.number_format = "0.00"
                cell.alignment = CENTER
            elif c in (COL_DESC, COL_READ) or c >= FIRST_EVID:
                cell.alignment = WRAP    # description / read / evidence / notes
            else:
                cell.alignment = CENTER            # score heatmap block

    last_scored = r

    # Summary rows — notional-weighted portfolio + simple average, live
    # formulas over the scored block.
    def rng(col: int, lock: bool = False) -> str:
        letter = get_column_letter(col)
        d = "$" if lock else ""
        return f"{d}{letter}{d}{FIRST_DATA}:{d}{letter}{d}{last_scored}"

    nt = rng(COL_NOTIONAL, lock=True)
    yt, cp = rng(COL_YTW), rng(COL_COMPOSITE)

    def wtd(range_: str, dp: int) -> str:
        return f"=IFERROR(ROUND(SUMPRODUCT({nt},{range_})/SUM({nt}),{dp}),\"\")"

    prow, arow = r + 1, r + 2
    pvals = {
        COL_COMPANY: "Portfolio (notional-wtd)",
        COL_YTW: f"=IFERROR(ROUND(SUMPRODUCT({nt},N({yt}))/SUMPRODUCT({nt}*ISNUMBER({yt})),2),\"\")",
        COL_COMPOSITE: wtd(cp, 2),
        COL_TIER: tier_formula(f"${get_column_letter(COL_COMPOSITE)}{prow}"),
    }
    avals = {
        COL_COMPANY: "Simple average",
        COL_YTW: f"=IFERROR(ROUND(AVERAGE({yt}),2),\"\")",
        COL_COMPOSITE: f"=ROUND(AVERAGE({cp}),2)",
        COL_TIER: tier_formula(f"${get_column_letter(COL_COMPOSITE)}{arow}"),
    }
    for i in range(NF):
        col = FIRST_SCORE + i
        pvals[col] = wtd(rng(col), 1)
        avals[col] = f"=ROUND(AVERAGE({rng(col)}),1)"

    for vals_, row_ in ((pvals, prow), (avals, arow)):
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=row_, column=c, value=vals_.get(c))
            cell.font = BOLD
            cell.fill = SUMMARY_FILL
            cell.border = MEDIUM_TOP if row_ == prow else THIN
            if c == COL_NOTIONAL:
                cell.number_format = "#,##0"
                cell.alignment = CENTER
            elif c in (COL_YTW, COL_COMPOSITE):
                cell.number_format = "0.00"
                cell.alignment = CENTER
            elif c == COL_TIER:
                cell.alignment = CENTER
            elif c >= FIRST_SCORE and c < FIRST_EVID:
                cell.number_format = "0.0"
                cell.alignment = CENTER
        ws.row_dimensions[row_].height = 20

    r = arow
    for name, status, why in gaps:
        r += 1
        ws.cell(row=r, column=COL_COMPANY, value=name).font = BOLD
        ws.cell(row=r, column=COL_CUSIP, value=GAP_CUSIPS.get(name, "")).alignment = CENTER
        ws.cell(row=r, column=COL_TIER, value=status)
        ws.cell(row=r, column=COL_NOTES, value=why).alignment = WRAP
        for c in range(1, len(headers) + 1):
            ws.cell(row=r, column=c).border = THIN

    # Conditional formats: tier and composite colors follow the live formula
    # values, and the score heatmap carries the 1-5 scale — so manual edits
    # (scores, weights, notionals) recolor themselves.
    tier_ref = (f"{get_column_letter(COL_TIER)}{FIRST_DATA}:"
                f"{get_column_letter(COL_TIER)}{arow}")
    for tname, fill in TIER_FILL.items():
        ws.conditional_formatting.add(
            tier_ref, CellIsRule(operator="equal", formula=[f'"{tname}"'],
                                 fill=fill))
    comp_letter = get_column_letter(COL_COMPOSITE)
    comp_ref = f"{comp_letter}{FIRST_DATA}:{comp_letter}{arow}"
    # The composite is shaded on the SAME 1-5 scale as the factor score cells,
    # not on the tier bands. Tier bands are only five buckets, so a 3.72 and a
    # 3.09 came out identically yellow while their score cells read 4 and 3 —
    # the verdict column was the least granular thing on the sheet. A color
    # scale anchored on the score palette's own endpoints and midpoint gives
    # the composite every shade in between.
    #
    # The anchors are FIXED numbers (1 / 3 / 5), never min/max of the data:
    # a 3.72 must look the same in every run, not be re-shaded relative to
    # whoever else happens to be in the batch.
    ws.conditional_formatting.add(
        comp_ref, ColorScaleRule(
            start_type="num", start_value=1, start_color=SCORE_FILL[1].start_color.rgb,
            mid_type="num",   mid_value=3,   mid_color=SCORE_FILL[3].start_color.rgb,
            end_type="num",   end_value=5,   end_color=SCORE_FILL[5].start_color.rgb))
    score_ref = (f"{score_col(0)}{FIRST_DATA}:"
                 f"{score_col(NF - 1)}{last_scored}")
    for v, fill in SCORE_FILL.items():
        ws.conditional_formatting.add(
            score_ref, CellIsRule(operator="equal", formula=[str(v)], fill=fill))
    # Each evidence cell mirrors its paired score cell's color — the score
    # sits exactly NF columns to its left, and the relative reference walks
    # cell by cell across the block.
    evid_ref = (f"{get_column_letter(FIRST_EVID)}{FIRST_DATA}:"
                f"{get_column_letter(COL_NOTES - 1)}{last_scored}")
    for v, fill in SCORE_FILL.items():
        ws.conditional_formatting.add(
            evid_ref, FormulaRule(
                formula=[f"{score_col(0)}{FIRST_DATA}={v}"],
                fill=fill, stopIfTrue=True))

    widths = {COL_COMPANY: 24, COL_DESC: 40, COL_CUSIP: 13, COL_FILING: 12,
              COL_NOTIONAL: 11, COL_YTW: 9, COL_COMPOSITE: 10, COL_TIER: 14,
              COL_OVERRIDE: 11, COL_READ: 34}
    for c in range(FIRST_SCORE, FIRST_EVID):
        widths[c] = 9
    for c in range(FIRST_EVID, COL_NOTES):
        widths[c] = 46
    widths[COL_NOTES] = 46
    for c, w in widths.items():
        ws.column_dimensions[get_column_letter(c)].width = w
    for rr in range(FIRST_DATA, last_scored + 1):
        ws.row_dimensions[rr].height = 76
    for rr in range(arow + 1, r + 1):
        ws.row_dimensions[rr].height = 76
    ws.row_dimensions[WROW].height = 14
    ws.row_dimensions[HDR].height = 30

    ws.freeze_panes = f"{get_column_letter(FIRST_SCORE)}{FIRST_DATA}"
    ws.auto_filter.ref = f"A{HDR}:{get_column_letter(len(headers))}{r}"
    ws.print_area = f"A1:{get_column_letter(COL_READ)}{r}"  # verdict view
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_xlsx)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build HY_Scorecard.xlsx from a run's factor JSONs.")
    runs.add_run_arg(ap)
    args = ap.parse_args()

    rd = runs.run_dir(args.run)
    factors_dir = runs.factors_dir(rd)
    out_xlsx = runs.scorecards_dir(rd) / "HY_Scorecard.xlsx"
    print(f"Run folder: {rd}")

    rows, problems, warnings = load_rows(factors_dir)
    attach_cusips(rows, rd)
    gaps = not_scored(rd)
    GAP_CUSIPS.update(read_gap_cusips(rd))
    warnings += stale_warnings(rows, rd.name)
    print(f"{len(rows)} factor JSONs loaded from {factors_dir}")
    print(f"{sum(1 for r in rows if r['cusip'])} CUSIPs matched from companies.txt")
    print(f"{sum(len(r['sources']) for r in rows)} web sources cited "
          f"({sum(len(r['uncited']) for r in rows)} uncited)")
    for p in problems:
        print(f"  PROBLEM: {p}")
    for w in warnings:
        print(f"  WARNING: {w}")
    for n, status, _ in gaps:
        print(f"  {status}: {n}")
    if not rows:
        return 1
    build_xlsx(rows, gaps, out_xlsx)
    print(f"Wrote {out_xlsx}")
    for r in rows:
        flag = "  MATURITY OVERRIDE -> capped 2.50" if r["overridden"] else ""
        print(f"  {r['composite']:.2f}  {r['tier']:<15} {r['d']['company']}{flag}")
    return 0 if not problems and not warnings else 1


if __name__ == "__main__":
    sys.exit(main())
