# Octus 1-Pager Pipeline

Scrape each company's Fundamentals 1-pager from Octus/FinDox **as HTML** (the
on-screen tear sheet page — real text), convert it to clean markdown, then
score it against the HY defensibility rubric and emit an XLSX scorecard.

> This project **does not scrape PDFs**. The FinDox "Full Tear Sheet" PDF
> export is image-only (screenshots), so extracting from it needs OCR and
> loses fidelity. The on-screen page is real HTML text, verified 100%
> content-complete vs the PDF (80+ values, character-exact). The old PDF+OCR
> path was removed on 2026-08-07 — see the note at the bottom of this README.

## Layout

```
scripts/                     all pipeline code — run stages from the project root
    runs.py                  shared run-folder resolution (imported by every stage)
    probe_names.py              stage 0: map names -> Octus dropdown rows (no capture)
    capture_tearsheet_html.py   stage 1: scrape 1-pagers as HTML
    capture_comps.py            stage 2: scrape the Comparables (peer) tables
    comps_stats.py              parse a comps table; peer median/quartiles/rank
    convert_capture_to_md.py    stage 3: HTML capture -> markdown
    build_scorecard.py          stage 4: factor JSONs -> HY_Scorecard.xlsx
    octus_tearsheet.py          login + the shared browser helpers
runs/YYYYMMDD/               one folder per run — everything a run produces
aliases.csv                  the one cross-run file (FinDox name mappings)
HY_Defensibility_Rubric.md   the scoring rubric behind stage 4
.auth/                       your saved login session (gitignored)
```

All commands below are run from the project root.

## One folder per run

**Every run gets its own folder, `runs/YYYYMMDD/`, and everything that run
produces lives inside it.** Runs don't share output and don't accumulate into
each other: a run's scorecard covers that run's companies, full stop.

```
runs/20260729/
    companies.txt      the run's list — what this run covered
    capture/           <stem>.html + <stem>.txt + manifest.csv    (stage 1)
    comps/             <stem>.html + <stem>.txt + manifest.csv    (stage 2)
    md/                <stem>.md                                  (stage 3)
    scorecards/
        factors/       <stem>.json — per-company working manifest
        HY_Scorecard.xlsx                                         (stage 4)
```

Every stage takes `--run YYYYMMDD` and defaults to today.

### The run's company list

`runs/<date>/companies.txt` is where the run's names live, one per line
(`#` comments ok), spelled as Octus search understands them. A line may carry
the holding's CUSIP after a pipe — `Medline | 58506QAA6` — only the name part
drives the FinDox search; the CUSIP feeds the scorecard's Bloomberg YTW
column and is optional per line.

- **Hand over a list** (a file, a paste) and it becomes that run's
  `companies.txt` verbatim.
- **Name companies in conversation** and they're written there at the start of
  the run, so the folder still records its own scope.

There is no project-level company list, and nothing carries a name from one run
into the next. If a run should cover a company an earlier run already did, that
name goes in the new run's list and gets scraped fresh into the new folder.

### Starting from a bond list: map first, capture later

When the input is a **bond list** (e.g. `80 Bonds.xlsx`: Bond / ISIN / Rating /
Industry / YTW) rather than a list of issuers, the run starts with a *mapping
stage* that writes nothing into `capture/`. Capture only begins once the user
has seen the map. Standing configuration for this stage (set 2026-10-14):

1. **Copy the source file into the run folder** (`runs/YYYYMMDD/<file>.xlsx`)
   so the run records its own input. CUSIP = `ISIN[2:11]` (the sheet's own
   `=MID(C2,3,9)`).
2. **ISIN → CUSIP → issuer.** The 6-character CUSIP prefix identifies the
   *issuer entity*, so it is matched first against every prior run's
   `bonds.csv` / `companies.txt` — a hit gives a proven issuer + Octus name
   for free. Finance vehicles and escrow shells (`AAR Escrow Issuer`,
   `Connect Finco`, `CQP Holdco`, `Noble Finance II`, `GCI LLC`, ...) are then
   **verified on the web** (search the ISIN / bond title; SEC 8-K or the
   indenture beats a data-aggregator page) to name the real obligor / parent.
   A prefix hit is only as good as the earlier run's name — check misnomers
   (e.g. *Connect Finco* is Viasat/Inmarsat, not Intelsat).
3. **Probe Octus without opening anything:**
   `python scripts/probe_names.py` types each name into the top search bar,
   opens the **Fundamentals** tab and records the dropdown rows to
   `runs/<date>/name_probe.csv` (`exact` / `contains` / `alias-only` / `none`).
   Names that find nothing are retried automatically as truncations
   (legal suffixes dropped → first two words → first word). Octus indexes
   issuers under shortened, re-ordered or parent names (`Allwyn` not `Allwyn
   Entertainment`; `GCI` → *Liberty Capital*), so a `none` on the full bond
   name is expected and not a failure. `--only "A,B"` / `--extra "X,Y"` probe
   subsets or extra permutations. No tear sheet is opened, so the capture
   manifest is untouched.
4. **Freeze the map** in `runs/<date>/name_map.csv`
   (bond → issuer → `search_name` → `octus_name` → evidence → note), write
   `companies.txt` (`search_name | CUSIP`, **sorted A–Z**) and `bonds.csv`.
   The search spelling is copied from `aliases.csv` when one exists so stems
   and aliases stay stable; new Octus-side names go into `aliases.csv`.
5. **Capture later**, as a separate instruction, under the standing capture
   directives: A–Z, a name not found on the first attempt is skipped (not
   retried mid-run), failures are handled in a separate pass, no artificial
   delays, one folder per run (resume with `--run`, never a new folder).

```
runs/20261014/
    80 Bonds.xlsx        the source list (copied in)
    bonds.csv            one row per bond: no, search_name, security, ISIN, CUSIP, rating, industry, YTW
    name_map.csv         the mapping + evidence + caveats (the thing to review)
    name_probe.csv       live Octus dropdown result per search term (stage 0b)
    companies.txt        the capture worklist (A–Z)
```

Probe gotcha: a dropdown result is **three separate page elements** — `NAME`,
`Public|Private`, `| ENTITY` — so a regex for `NAME | ENTITY` on one element
matches nothing and every name looks like `none`. `probe_names.py` rebuilds the
row from the entity element backwards.

**Intermittent `not-reached` on names Octus clearly finds (diagnosed 2026-10-14,
Charter / Venture Global / Vodafone).** The row click *works*: a FinDox tab
opens at `fundamentals-v2/<id>/tear-sheet`, but the SSO handoff sometimes
bounces it to `findox.com/login/440` or back to the Octus dashboard (a ~8k-char
"no breadcrumb" stub), so the 35 s wait never sees a tear sheet. It is not a
naming problem and not an expired login (the same session captured 77 others).
Fix: retry once; if it still misses, read the tear-sheet id from a manual
click (the new tab's URL) and put `Name | https://www.findox.com/fundamentals-v2/<id>/tear-sheet`
in `runs/<date>/urls.txt` — direct URLs went through first time (Vodafone 1410,
Venture Global 2608, H.B. Fuller 5956). The capture script now also clicks the
name end of a result row rather than its centre.

### Resume, don't respawn

A disrupted run is resumed by re-running the same command — never by pointing a
stage at a new folder.

- **Same day:** just re-run. The stage lands in the same `runs/<today>/`
  folder, the manifest is current (it's rewritten after every company), and
  anything already done is skipped.
- **A later day:** pass `--run <original date>` so the work goes back into the
  folder it started in.

`--run` on a folder that doesn't exist is an error, not a new run — a typo
shouldn't quietly start an empty run somewhere nobody is looking. Today's
folder is created by the first stage that actually writes into it, so a run
that can't start leaves nothing behind.

That same skip logic is why **a genuinely fresh pass over a name inside an
existing run folder needs `--redo`**: resuming and refreshing look identical
from the command line otherwise.

### `aliases.csv` — the one cross-run file

FinDox lists some issuers under former/parent/group names (Reworld → Covanta,
IHO Verwaltung → Schaeffler, Williams Scotsman → WillScot Mobile). That's
knowledge about FinDox, not about any one run, so it lives in
[`aliases.csv`](aliases.csv) at the project root and outlives every run folder:

| Column | Meaning |
| --- | --- |
| `requested_name` | The name as asked for |
| `findox_name` | What FinDox lists it under — used as the fallback search term |
| `stem` | Stable filename stem, so a company keeps the same filename run to run |
| `status` | `no-access` if the subscription doesn't cover it (skips a pointless search) |
| `note` | Why, for the human reading it later |

Stage 1 reads it for hints and writes back what it learns, so a resolution
found in one run helps the next. It is a lookup table, never a worklist — no
stage ever runs "everything in aliases.csv".

## What a run does by default

**Scrape + XLSX — the full pipeline, end to end.** Unless you say otherwise, a
run means every stage: capture the tear sheets, capture their peer tables,
convert them to markdown, score them, and build `HY_Scorecard.xlsx`.

Say so and it stops earlier — "scrape only" ends after stage 2, "scrape and
convert" after stage 3. Stopping early is a per-run instruction, not a mode:
the next run is a full run again unless you say otherwise.

```bash
python scripts/capture_tearsheet_html.py && python scripts/capture_comps.py && python scripts/convert_capture_to_md.py
```

Stage 4's scoring pass runs inside Claude Code (subagents, no API key — per the
standing no-`ANTHROPIC_API_KEY` directive), then:

```bash
python scripts/build_scorecard.py
```

## The pipeline

1. **Scrape 1-pagers as HTML** — `python scripts/capture_tearsheet_html.py` reads the
   run's `companies.txt`, drives the Octus web app with your own logged-in
   session (search → Fundamentals → tear sheet), scrolls the page to full
   render, and saves per company into **`runs/<date>/capture/`**:
   `<stem>.html` (raw source, audit fallback) and `.txt` (visible text — the
   extraction source), plus one merged `manifest.csv`.
2. **Capture the peer tables** — `python scripts/capture_comps.py` walks the
   same click-path, then swaps the last path segment
   (`fundamentals-v2/<id>/tear-sheet` → `/comparables`) and saves the obligor's
   Octus Comparables table into **`runs/<date>/comps/`**: `<stem>.html`,
   `<stem>.txt` and a `manifest.csv` recording the peer count and peer names.
   That table is the only place Octus publishes a peer set — subject and peers
   sit in one grid on identical metric definitions, so their leverage and
   coverage are directly comparable. Peer counts vary a lot (nine for a large
   airline, one for Kedrion), which is why the manifest and the scorecard's
   Comps tab both carry N. Some header cells render the company as a logo
   rather than text, so the parser reads `alt`/`title` attributes as well —
   without that, several columns come back unnamed.
3. **Convert HTML → markdown** — `python scripts/convert_capture_to_md.py`
   deterministically cleans each capture into **`runs/<date>/md/`**: strips
   the app chrome, dedupes zero-width-doubled chart labels, joins
   label + tab-value lines into pipe tables with empty cells preserved. No
   OCR, no LLM tokens, no known errors (batch sanity check: 31/31 clean).
4. **Score against the rubric** — take the run's markdowns in
   `runs/<date>/md/` and score each one against
   [`HY_Defensibility_Rubric.md`](HY_Defensibility_Rubric.md), **strictly name
   by name**: every company is scored independently against the anchor
   definitions, never against the other companies in the list — the rubric's
   own Scoring Discipline mandates this ("Score against the anchors, not
   against other obligors"), and the only peer-relative element is *inside*
   Factor 1 — whose anchors are written against a peer median. The peer set
   captured in stage 2 is **reference, not an input**: it is reproduced on the
   scorecard's Comps tab so the peer context behind a score is visible, while
   the score itself is still the anchor match, with the anchors' absolute
   bands doing the work. Peer sets are Octus's own and industry-defined, so
   they mix rating qualities — an airline set carries Delta and United beside
   post-restructuring Latin American carriers — which is a further reason the
   medians inform rather than determine. Per
   company: a one-line business description, eight 1–5 factor scores each
   backed by 1–2 documented evidence points with an (H)/(M)/(L) confidence
   tag, plus a maturity-wall override judgment and post-tear-sheet events —
   the judgment surfaces as the scorecard's "Maturity override" column and
   arms its 2.50 composite cap.

   **Every claim carries its source.** Evidence is a *list of points*, each
   tagged with where it came from — the tear sheet (naming the section) or the
   web (publisher, date and the actual URL):

   ```json
   "macro_sensitivity": {"score": 2, "confidence": "M", "evidence": [
     {"text": "~$7.1B of $29.4B gross debt is SOFR-based term debt",
      "src": "1P", "section": "Cap Structure"},
     {"text": "Fitch expects a 2026 operating loss on fuel", "src": "web",
      "publisher": "Fitch Ratings", "date": "2026-05-14",
      "url": "https://www.fitchratings.com/..."}]}
   ```

   The same shape applies to `post_tearsheet_events`, `override.rationale`
   and `notes`. `description` is one factual line (~20 words) condensed from
   the tear sheet's own business description — 1-pager sourced throughout.

   URLs must be the actual URL that was read, never one reconstructed from
   memory. A web point with no URL is the rubric's uncited claim: it renders
   `[W?]`, is flagged amber on the Sources tab, and makes the build exit
   non-zero. Factor JSONs from before this schema (plain evidence strings)
   still build — the string renders untagged and the console reports it.

   **A distorted metric is corrected in the SCORE, not just in the notes.**
   Tear sheets sometimes compute a headline ratio off a definition that
   flatters it — PRA Group's 2.67x net leverage runs on a Pro Forma EBITDA
   embedding $869M of recoveries applied to principal, i.e. return of purchase
   capital rather than earnings; the honest figures are ~7.4x and ~1.9x. When
   that happens, **score the corrected number and re-derive from it**. Do not
   score the headline and explain the problem in Notes: a reader comparing the
   score column never sees the note, and the row silently outranks names that
   were measured honestly. Notes explain the correction; they never absorb it.

   Write the corrected hard metrics into the factor JSON so the build can
   check them:

   ```json
   "key_metrics": {"coverage": 1.9, "net_leverage": 7.4}
   ```

   **Fin Metrics is set by formula, not by the scorer (2026-10-15).** The
   same company re-scored on an identical tear sheet got different Fin Metrics
   scores across runs, because each scorer re-adjusted EBITDA its own way.
   `build_scorecard.py` now overwrites the scorer's Fin Metrics score with a
   formula on the tear sheet's printed LTM numbers: grades for net leverage,
   reported EBITDA ÷ cash interest, and GAAP FCF, averaged and rounded down,
   with a 5 only for net leverage ≤1.5x, coverage ≥8x and positive FCF (exact
   bands in `fin_formula()` and on the Method tab). The formula's inputs lead
   the evidence cell; the scorer's own notes follow as context. Scorers still
   fill in a Fin Metrics score (the schema needs one), but it no longer
   counts.

   **Only the LTM column counts — a blank is missing, not borrowed
   (2026-12-07).** Octus fills a new quarter in pieces: income statement
   first, then cash flow, then debt, so the LTM cell of a row can sit at `-`
   for weeks after the issuer reports. The formula used to read the last
   *numeric* cell, which quietly fell back to the prior full year: Allison's
   Nov-2026 sheet had LTM cash interest blank, so FY2025 interest (before the
   Dana deal debt) gave 10.3x coverage and a fortress 5; once Octus filled it
   the real figure was 6.7x and a 4. Now:
   - blank LTM **EBITDA, cash interest or GAAP FCF** → the formula stands
     down, the scorer's score is kept, and the evidence cell and console both
     say which input was missing;
   - blank LTM **net leverage** → leverage is left out of the average (no
     fortress 5 possible) and flagged.

   A flagged name is a data gap at Octus, not a scoring call — check the
   issuer's own release before leaning on its Fin Metrics.

   **Stale filing basis — when the sheet outlives the obligor.** If a tear
   sheet's filing date basis is **more than two quarters behind the run**, stop
   and find out why before scoring it; `build_scorecard.py` flags these on the
   console so they can't slip through. A stale stamp is rarely a capture
   defect. It usually means the issuer stopped reporting — acquired and
   delisted, taken private, in restructuring — or simply that it reports
   semi-annually, which is normal for some European names and not a finding at
   all. The web protocol answers which, and Octus's own `Next Reporting Date:
   N/A` is a strong tell that no further filing is coming.

   The question that matters is **what the exposure actually consists of
   today**. Where the obligor was succeeded — Parkland's notes became Sunoco
   LP's in the Nov-2025 exchange — the successor is what the holder is exposed
   to, so **the successor is what gets scored**: capture its tear sheet into
   the same run (add it to `companies.txt` with a line saying why it was
   added), and score the row off that sheet. The row keeps the name of the
   exposure, so it stays findable as the position it is:

   ```json
   "exposure": {"note": "Sunoco LP acquired Parkland Oct-2025 and is the real
                         obligor — scored off Sunoco's tear sheet.",
                "scored_from": "Sunoco LP",
                "scored_from_stem": "Sunoco LP_octus_tearsheet"}
   ```

   That note leads the **Portfolio read** column, so the succession is visible
   in the verdict block rather than buried in Notes; the filing date basis
   becomes the successor's; and the Sources tab's 1P row links to the sheet
   actually scored rather than the one the row is named after.

   Where no successor sheet can be had — not in the subscription, or none
   exists — keep the stale score but say so plainly in the exposure note, so
   the row is never mistaken for a current read. What is not acceptable is a
   silently stale row sitting in a ranking as though it were comparable.

   This is a judgment call, not a decision tree: investigate, then say what the
   exposure really is.

   **Methodology at a glance:**
   1. *Inputs* — the Octus tear sheet (captured HTML → text) is the sole
      authority for hard financials; a fixed five-query web protocol per
      name covers soft factors and post-filing events (uncited = doesn't
      count).
   2. *Scoring* — one independent LLM pass per company: eight factors, 1–5,
      against the rubric's absolute anchor definitions; every score carries
      1–2 evidence points tagged (H)/(M)/(L).
   3. *Arithmetic* — none in the LLM. The workbook computes everything:
      Composite = SUMPRODUCT(weights row × scores), capped at 2.50 on a
      maturity override; the Method-tab weight cells are the model's input.
   4. *Output* — one xlsx per run: ranked Scorecard + run-agnostic Method
      tab + a Sources tab carrying every citation as a live link;
      unscoreable names appear as explicit "not scored" rows.

   Per-company factor JSONs (the crash-safe working manifest) land in
   `runs/<date>/scorecards/factors/`, the deliverable beside them. Same resume
   discipline as every other stage: a re-run skips companies whose factor JSON
   already exists.

   **Output: ONE deliverable file — `runs/<date>/scorecards/HY_Scorecard.xlsx`**,
   one row per company. Tab 1 "Scorecard": verdict columns first —
   Company | What it does | CUSIP | Filing date basis | Notional | YTW |
   Composite (2 dp) | Tier | Maturity override | Portfolio read — then the 8
   score columns as one contiguous
   color-coded heatmap block, then the 8 evidence columns, then Notes. Factor
   columns are headed by short codes (Fin Metrics, Moat, AI, Macro, Industry,
   Reg/Policy, Conc., ESG/Gov — full names on the Method tab; evidence cell =
   per-factor confidence tag + the 1–2 evidence points, each closing with its
   source marker, e.g. "(H) Net leverage 2.9x, coverage 11.6x [1P·Fin
   Summary]. No maturities before 2029 [1P·Cap Structure]"). Sorted by
   composite; ranking is
   presentation only — no number depends on more than one company. Two live
   summary rows sit under the scored names: Portfolio (notional-wtd) and
   Simple average (each aggregating composite, YTW and the factor columns).

   **The sheet is the model:** the Method-tab weight cells are THE input — a
   gray weights row above the score columns reads them cell-for-cell, and
   Composite = `ROUND(MIN(SUMPRODUCT(weights row, scores),
   IF(Maturity override="YES",2.5,5)),2)` — one visible multiplication,
   capped at 2.50 only when the rubric's maturity-wall override fires (YES
   highlighted amber; pre-cap composite in Notes). Edit a weight on the
   Method tab and every composite/tier recomputes (rows don't re-sort
   themselves). Tier is a formula over the composite. YTW =
   `IF(CUSIP="","",BDP("/cusip/"&CUSIP,"YLD_YTW_MID"))` — Bloomberg mid
   yield-to-worst, populates only with a running Bloomberg terminal; blank
   CUSIP stays a clean blank. Notional is keyed in manually (any one unit,
   $MM suggested); names without a notional drop out of the portfolio
   weighting. There is NO blended-confidence column (removed at the user's
   direction 2026-08-07 — the per-factor (H)/(M)/(L) tags in the evidence
   cells cover it).

   The XLSX is built from **the factor JSONs in that run's folder only**.
   Companies the run asked for but couldn't score are read from the run's own
   capture manifest and emitted as explicit "not scored" rows (`no-access`,
   `not-reached`, `bad-capture`, `error`) rather than silently missing — so the
   gaps are the run's actual gaps, never a leftover from a previous one.

   **Tab 3 "Sources" resolves every marker.** One block per company: the tear
   sheet itself (hyperlinked to that run's own captured markdown, so a `[1P]`
   number can be checked against the page it came from), then each web source
   as a numbered row — `W#` | publisher | date | the factors citing it | a
   live hyperlink. Sources are de-duplicated on URL, so one source cited by
   two factors keeps one number and one row listing both. A company scored
   from the tear sheet alone says so explicitly.

   This tab exists because **Excel allows exactly one hyperlink per cell** —
   an evidence cell citing three sources cannot hold three live links. Keeping
   the URLs on their own tab is what lets the evidence prose stay readable
   while every link stays one click away.

   Tab 2 "Method" is **methodology only and identical for every run** — no
   run-specific content (not-scored names live on the Scorecard as explicit
   rows). Six sections (scoring approach / the eight factors — what & basis /
   the model / market data columns / color legend / scope & caveats) with the
   weight cells styled as
   INPUT cells (yellow fill, blue figures — finance convention) feeding the
   Scorecard's weights row; **flat base weights — the sector overlay matrix
   was never built; disclosed, not silently assumed**. No arithmetic happens
   in the LLM: composite and tier are live sheet formulas.

   **Input scope: 1-pagers PLUS targeted web search.** The tear sheet stays the
   sole source for hard financials (Financial Metrics, Concentration, capital
   structure, leverage / coverage / liquidity — web facts never silently
   replace table values). Web search supplements the soft factors (AI
   Disruption, Regulatory, Industry, ESG/sponsor) and catches material credit
   events after the tear sheet's filing date basis (rating actions,
   refinancings — these feed the Notes column, flagged as post-tear-sheet).
   Guardrails:
   - **Identical search protocol for every company** (rating actions,
     regulatory/litigation, AI exposure, sponsor/governance, recent credit
     events) so scores stay comparable across well-covered and quiet names.
   - **Every web evidence point is cited** — publisher, date and the real
     URL on the point itself, surfaced in the cell as a `[W#]` marker and on
     the Sources tab as a live link; uncited web claims don't count as
     evidence and fail the build.
   - **Confidence ladder:** High = tear-sheet hard tables; Medium =
     tear-sheet narrative or reputable cited web facts; Low = inference.
     Web search upgrades soft factors to Medium at best — never High.

   **Per-factor basis** (mirrored on the workbook's Method tab, section 2):

   | Factor (weight) | Scored from | Anchor poles (5 → 1) | Typical tag |
   | --- | --- | --- | --- |
   | Fin Metrics (25%) | FORMULA in `build_scorecard.py` on the tear sheet's printed LTM net leverage, reported EBITDA ÷ cash interest and GAAP FCF (see `fin_formula()`); no web input; scorer's score is replaced | Coverage >4x, +FCF, no maturities <24m → distressed, cash burn, no refi path | (H) |
   | Moat (18%) | Business description + strengths/weaknesses narrative, tested against margin history and backlog/contract disclosures | Entrenched position, pricing power, contracted revenue → price-taker in structural decline | (M) |
   | AI (12%; rubric pins ~20% Tech/Media in the unbuilt overlay) | Business model vs the anchor ladder + dedicated AI web search; mostly inference | Insulated (physical/regulated/essential) or AI tailwind → core revenue in substitution's path, no pivot | (L) |
   | Macro (12%) | Demand character + revenue/EBITDA swings; fixed/floating mix and maturities from the cap-structure table; FX from geographic mix | Non-cyclical, fixed long-dated debt, no FX → deeply cyclical, floating/near-term refi, unhedged FX | (M) |
   | Industry (10%) | Sector commentary + trends in the sheet's data + cited web news — sector-level, independent of issuer execution | Growing market, rational supply, high barriers → secular decline, price wars, low barriers | (M) |
   | Reg/Policy (10%; ~20% Healthcare/Utilities in the unbuilt overlay) | Sector's regulatory footprint + regulatory/litigation web search (cited) | Light-touch or policy tailwind → pending binary threat (franchise loss, mandated pricing) | (M) |
   | Conc. (8%) | Concentration disclosures in the tables — top customer, segment, geography, supplier | No critical dependency → existential single node whose failure triggers default | (H) |
   | ESG/Gov (5%) | Key events + sponsor distributions in the cash-flow tables + litigation & governance web searches | Aligned sponsor, clean record → value-extractive sponsor, fraud/restatement risk | (M) |

   **Presentation (the file goes straight to the user's MD — it must read
   as a finished exec deliverable, not a data dump):**
   - Frozen panes: header row + the verdict columns (through Portfolio
     read) stay visible while factor detail scrolls right; autofilter on
     the header row; rows pre-sorted by composite.
   - Tier cells color-coded to the rubric bands in restrained tones (Very
     Defensive → soft green … High Risk → soft red — no neon), every
     per-factor score cell carries the same 1–5 color scale, and each evidence
     cell mirrors the color of its paired factor score (score 3 → yellow
     evidence cell) — all via conditional formatting, so manual edits recolor
     themselves.
   - **The Composite column shades on the same 1–5 scale as the factor score
     cells, not on the tier bands.** Tier bands are five buckets, so a 3.72
     and a 3.09 came out identically yellow while their own score cells read
     4 and 3 — the verdict column was the least granular thing on the sheet.
     It is a color scale across the score palette (weakest → middle →
     strongest), giving every shade in between. The anchors are **fixed
     values 1 / 3 / 5, never the run's min and max**: a 3.72 must look the
     same in every run rather than being re-shaded relative to whoever else
     is in that batch. Tier keeps its categorical band colors, so nothing is
     lost.
   - Score columns narrow and centered; composite bold, 2-dp number format;
     evidence columns wide with wrapped text and top-aligned cells;
     consistent professional font (Calibri 10–11), styled header row
     (dark fill, white bold), subtle row banding.
   - A small title block (report name, run id, filing-date-basis range, "scored
     per HY Defensibility Rubric — see Method tab") above the table; Method
     tab formatted the same way with its legends as proper small tables.
   - Print-sane: page setup landscape, fit-to-width on the verdict columns
     so a PDF export of the leftmost view is clean.

Nothing about the paywall is bypassed: you sign in yourself, once, in a real
browser window. No credentials are typed by these scripts or stored here.

## Setup

```bash
pip install -r requirements.txt
```

```bash
python -m playwright install chromium
```

## 1. Sign in (one time)

```bash
python scripts/octus_tearsheet.py login
```

A browser window opens on the Octus sign-in with your email pre-filled and the
Continue step already clicked. **You type only the password** (and MFA). Leave
the window open — it closes itself once the session is saved to `.auth/`
(gitignored). Re-run this only when the session expires.

## 2. Scrape the 1-pagers

```bash
python scripts/capture_tearsheet_html.py
```

Before running, `runs/<today>/companies.txt` must hold this run's names (see
*The run's company list* above).

Keep spellings stable **for a name across runs** — the manifest and
`aliases.csv` are keyed on the requested name, so "Hudbay Minerals" and "HudBay
Minerals" are two different entries. If a name was captured before, copy its
exact spelling out of `aliases.csv`.

Every capture is sanity-checked before being accepted (minimum text length +
required sections present: Capital Structure, Financial Summary, Liquidity) —
a half-rendered page is recorded as `bad-capture` and retried on the next run,
never silently kept.

By default the browser is **visible** — you can watch it work, and it behaves
like a person clicking. Add `--headless` to hide it.

### Options

| Flag | Default | Meaning |
| --- | --- | --- |
| `--run YYYYMMDD` | today | Run folder to work in; use it to resume a run started on an earlier day |
| `--headless` | off (visible) | Hide the browser window |
| `--delay N` | `2.5` | Base seconds between companies (a random bit is added) |
| `--redo` | off | Recapture even if a good capture already exists |

### `manifest.csv` status values

| Status | Meaning | Re-run behavior |
| --- | --- | --- |
| `ok` | Page captured and sanity-checked | Skipped (`--redo` to refresh) |
| `no-access` | Sheet exists but isn't in the subscription | Skipped (`--redo` to re-check) |
| `not-reached` | Tear sheet page never reached for this name | Retried |
| `bad-capture` | Page reached but capture failed sanity checks | Retried |
| `error` | Unexpected failure; see the `note` column | Retried |

Every status other than `ok` becomes a "not scored" row on that run's
scorecard, so nothing disappears quietly.

### Name aliases

The script resolves FinDox's alternate listings twice over: after 5s with no
text-matching result it clicks the top dropdown suggestion (Octus's own alias
search), and if the tear sheet still isn't reached it re-searches under the
`findox_name` recorded in [`aliases.csv`](aliases.csv) when one exists. Review
alias captures in the manifest after adding new companies.

## 3. Capture the peer tables

```bash
python scripts/capture_comps.py
```

Reaches each obligor's tear sheet the same way stage 1 does, then swaps the
last path segment to `/comparables` and captures Octus's peer table into
**`runs/<date>/comps/`**. Same options as stage 1 (`--run`, `--redo`,
`--headless`, `--delay`) and the same resume behaviour.

`manifest.csv` here records the **peer count and peer names** per obligor, so a
thin peer set is visible before it reaches the scorecard. Coverage is uneven by
nature: a large airline gets nine peers, Kedrion gets one. A capture is
accepted with as few as one peer — thin is not broken — and the Comps tab
states N against every median so the reader can judge the benchmark.

Sanity checks differ from stage 1's: the comps page ends in bare numbers rather
than a "Footnotes" heading, so the end-of-render sentinel is the table's
closing row label (`Change in Cash excl. Other Effects`) alongside the credit
metric rows. A page that stopped rendering partway fails as `bad-capture` and
retries on the next run.

## 4. Convert to markdown

```bash
python scripts/convert_capture_to_md.py
```

Writes one `.md` per capture into **`runs/<date>/md/`** (source header
comment included). Re-runs skip markdown already newer than its capture
(`--redo` to force). Purely deterministic text cleanup — the markdown contains
exactly what the page said, character-for-character.

## 5. Build the scorecard

```bash
python scripts/build_scorecard.py
```

Reads every factor JSON in `runs/<date>/scorecards/factors/` (plus any CUSIPs
from `companies.txt`, and the peer tables from `runs/<date>/comps/`) and writes
`runs/<date>/scorecards/HY_Scorecard.xlsx`. No arithmetic happens in the LLM:
composite, tier, YTW and the portfolio aggregates are written as live Excel
formulas; the script computes the same composite only for sorting and the
console printout.

Four tabs: **Scorecard** (ranked, the model itself), **Method** (weights and
how to read it), **Comps**, and **Sources**.

The **Comps tab** carries one block per obligor — the Octus peer set by name,
each peer's net leverage, first-lien net leverage and interest coverage, the
peer median, and the obligor's rank within the set. Ratios only: peers report
in mixed currencies (an airline set carries CAD and BRL beside USD), so
absolute figures would not be comparable across a row while ratios are. A
median drawn from fewer than four peers is marked `thin`, and an obligor with
no captured table says so rather than showing a blank block.

It is **reference, not an input.** Factor 1 is scored against the rubric's
anchors exactly as before; the tab exists so the peer context behind a score is
visible instead of inferred. Octus's peer sets are industry-defined and mix
rating qualities — Delta and United sit in American Airlines' set — so a
median there is a useful benchmark to read against, not one to score off
mechanically.

The console reports the sourcing state of the run — how many web sources were
cited, how many uncited — and the build **exits non-zero** on a `PROBLEM`
(unusable JSON, which drops that company) or a `WARNING` (missing description,
uncited web claim, legacy untagged evidence). The workbook is still written
either way: a gap belongs on the deliverable where it can be seen, not hidden
behind a failed build.

## Looking like a person, not a bot

You have a subscription and you're clicking what you'd click anyway — this
just does it for you. A few choices keep it looking that way rather than like
a scraper:

- **Saved browser profile** (`.auth/profile`) — carries your real cookies,
  local storage and device fingerprint across runs, the strongest "returning
  human" signal. It's why you only log in once.
- **Visible browser by default** — headed is marginally less bot-like than
  headless and lets you supervise. (The bigger automation tell is the WebDriver
  flag, present either way; this script does **not** try to spoof it — you're a
  real licensed user, so it doesn't need to.)
- **Human-scale pacing** — randomized pauses between clicks and companies, and
  slightly uneven typing, instead of instant machine-gun actions. Also gentler
  on the server.

Run big lists in modest batches rather than hundreds back-to-back, and it
reads like normal use.

## How it works

Reproduces the manual click-path, then saves the page instead of downloading:

```
search company name
  -> "Fundamentals" tab in the search dropdown
  -> click the fundamentals result row  ("NAME | ENTITY")
  -> automatic SSO handoff (app.octus.com -> www.findox.com/sso)
  -> tear sheet page (findox.com/fundamentals-v2/<id>/tear-sheet)
  -> scroll to full render
  -> save page HTML + visible text
```

Non-obvious details it depends on, all learned the hard way:

- **The Fundamentals tab is required.** The *Companies* row opens a company
  dashboard, not a tear sheet — only the *Fundamentals* row routes through the
  SSO to the tear sheet.
- **The `Fundamentals (N)` count lags.** It can read `(0)` for a company that
  actually has entries, then correct itself. The script never trusts that
  number; it opens the tab and looks for an actual result row.
- **Octus embeds Pendo onboarding tours** that pop up at random and steal
  keyboard focus, silently breaking the search. The script blocks Pendo so it
  can't interfere. This was the cause of every "it worked, now it doesn't"
  moment during development.
- **The "not in your subscription" modal** blocks the whole app if left open;
  the script cancels it (only ever Cancel, never Request Access) and records
  `no-access`.

You never need the numeric tear sheet id — the search resolves the name.

## Troubleshooting

**"Not signed in. Run: python scripts/octus_tearsheet.py login"** — the Octus session
expired. Re-run the login step. This is the one part that can't be automated,
and shouldn't be.

**A company comes back `not-reached`** — retry once (the dropdown count lag
can cause a false negative). If it persists, search that name by hand in the
visible browser; FinDox may list it under another name — put the FinDox
spelling in the run's `companies.txt` and add the mapping to `aliases.csv`.

**"No run folder runs/YYYYMMDD"** — `--run` only ever points at a run that
already exists. Drop the flag to start today's run, or check the date.

## Removed: the PDF + OCR path

An earlier version of stage 1 downloaded the "Full Tear Sheet" PDFs and
extracted them with OCR (Docling + RapidOCR). **That path was removed on
2026-08-07** — it was ~400 lines and pulled in heavy OCR dependencies for a
fallback that the HTML capture had already made redundant.

It is not missed: the PDFs are image-only screenshots (pymupdf4llm returns
empty output on them), so OCR was mandatory and lossy — narrative bullets
garbled, Cash Flow Bridge financing rows merged, small percent cells lost
decimals ("1766%" = 17.66%), and prose could carry plausible wrong numbers
(NRG "$11B buybacks" → "$1B"). The on-screen HTML is real text and verified
content-complete against the PDF.

The project is not under version control, so this code is genuinely gone (the
folder lives in OneDrive, whose recycle bin is the only recovery path, and only
for a limited window). If a page capture is ever truly impossible, the honest
fix is to repair the capture rather than rebuild an OCR pipeline.

## Worth knowing: sanctioned alternatives

Both are supported paths that won't break when the UI changes — worth pricing
with your account team before leaning hard on browser automation:

- **Fundamentals REST API / Excel add-in / Snowflake share** — Octus lists all
  three as delivery methods for Fundamentals data.
- **Octus MCP Connector** — `https://mcp.octus.com/mcp` (OAuth 2.0 + PKCE),
  usable directly from Claude. Returns fundamentals data with citations rather
  than the rendered 1-pager, so it complements this tool rather than replacing
  it.

Bulk automated retrieval may sit under your subscription terms — worth a quick
check with that same team.
