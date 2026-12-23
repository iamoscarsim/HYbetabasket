# HYbetabasket: Project Overview

A one-page brief on what this project is and how it works. For operating detail (setup, login, script options, troubleshooting), see `README.md`. The scoring rules are in `HY_Defensibility_Rubric.md`.

## What it does
It takes a list of high-yield bonds and scores each issuer's **credit defensibility** from 1 to 5, meaning how well the issuer would hold up under stress. The output is an Excel scorecard.

The main source is the issuer's **Octus (FinDox) Fundamentals tear sheet**, a one-page credit summary. Web research on recent events supplements it.

## Pipeline
| Stage | Script (in `scripts/`) | What it does |
|---|---|---|
| 0. Map | `probe_names.py` | Turns a bond list (ISIN/CUSIP) into the issuer names Octus will find. Matches against earlier runs first, then probes the Octus search. |
| 1. Capture | `capture_tearsheet_html.py` | Drives the Octus web app with the user's own logged-in browser session. Saves each tear sheet as HTML and text. No PDFs, no OCR. |
| 2. Comps (optional) | `capture_comps.py` | Captures Octus's peer comparison table. It is shown for reference and never scored. |
| 3. Convert | `convert_capture_to_md.py` | Cleans each capture into markdown, with tables kept intact. Deterministic; no AI involved. |
| 4. Score | Claude Code subagents, one per issuer | Each subagent reads one tear sheet, researches recent events on the web, and writes a factor JSON. No API key is used. |
| 5. Build | `build_scorecard.py` | Turns the factor JSONs into `HY_Scorecard.xlsx`, computing composites, tiers, a sources tab and a method tab. |

## Run folders
Each run lives in its own folder, `runs/YYYYMMDD/`, and contains:
- **Inputs:** `companies.txt` (the issuer list, as `Name | CUSIP`) and `bonds.csv`.
- **Working files:** `capture/`, `md/` and `scorecards/factors/*.json`.
- **Output:** `scorecards/HY_Scorecard.xlsx`.

Runs are independent: a new list means a new folder. A disrupted run is resumed with `--run YYYYMMDD`. The one file shared across runs is `aliases.csv`, which maps names to the spellings Octus uses.

## Scoring
There are eight factors, each scored 1–5 against written anchors in the rubric. Each name is scored on its own, never ranked against the others.

| Factor | Weight |
|---|---|
| Financial Metrics | 25% |
| Business Defensibility / Moat | 18% |
| AI Disruption | 12% |
| Macro Sensitivity | 12% |
| Industry / Micro | 10% |
| Regulatory & Policy | 10% |
| Concentration | 8% |
| ESG / Event / Governance | 5% |

- **Composite and tiers.** The composite is the weighted average of the eight scores. It maps to a tier:
  - Very Defensive: 4.25 and above
  - Defensive: 3.75 and above
  - Moderate: 3.00 and above
  - Elevated: 2.25 and above
  - High Risk: below 2.25
- **Financial Metrics is set by formula, not by the scorer**, so the same tear sheet always gives the same score. The formula grades three LTM figures from the tear sheet:
  - net leverage
  - reported EBITDA ÷ cash interest
  - GAAP free cash flow

  A blank LTM cell counts as missing and is flagged. It is never filled from an older column.
- **Maturity override.** A large maturity due within 18 months, combined with weak liquidity, caps the composite at 2.50.
- **Evidence.** Every score carries 1–2 evidence points. Each point is tagged with its source: the tear sheet section, or a web page with publisher, date and real URL. Uncited web claims are flagged.
- **Distorted metrics.** Where a headline metric is distorted, for example by aggressive add-backs, the corrected number is the one scored. Notes explain the correction.

## Known caveats
- **Scoring noise.** Re-scoring the same tear sheet can move a judgment factor by about ±1, so composite moves under about 0.2 are noise. Big unexplained moves get an independent re-score, and the earlier pass is kept in `factors_pass1/`.
- **Octus timing.** Octus loads a new quarter in pieces (income statement, then cash flow, then debt), usually within about two weeks of the issuer's release. A tear sheet can lag the issuer.
- **Stale or succeeded issuers.** If a tear sheet's data is more than two quarters old, find out why before scoring it. When an issuer has been acquired, score the successor's sheet.

## Current state (Dec 2026)
The latest run is `runs/20261207`: 58 bonds, 58 issuers, comps skipped. It includes a summary against the Nov run in `Run_Summary_20261106_vs_20261207.md`.

**Dependencies:** Python with `playwright` and `openpyxl`, plus an Octus/FinDox subscription and login.
