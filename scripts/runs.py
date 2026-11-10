#!/usr/bin/env python3
"""
Run-folder resolution, shared by every stage.

One folder per run: ``runs/YYYYMMDD/``. Everything a run produces lives inside
it, so a run is self-contained and nothing accumulates across runs.

    runs/20260729/
        companies.txt      the run's ask — one name per line
        capture/           <stem>.html + <stem>.txt + manifest.csv   (stage 1)
        md/                <stem>.md                                (stage 2)
        scorecards/
            factors/       <stem>.json  (crash-safe working manifest)
            HY_Scorecard.xlsx                                       (stage 3)

Resume, not respawn
-------------------
``--run`` is how a run is named. Without it a stage uses **today's** folder,
creating it only if the run is genuinely starting today. A disrupted run is
resumed by re-running the same command — same day that's automatic, a later day
needs ``--run 20260729`` so the work lands back in the folder it started in.
Stages never invent a new folder to recover into.

The one thing that deliberately outlives a run is ``aliases.csv`` at the
project root: FinDox lists some issuers under former/parent names (Reworld ->
Covanta, IHO Verwaltung -> Schaeffler), and that mapping is knowledge about
FinDox, not about any one run.
"""

from __future__ import annotations

import csv
import re
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent   # project root (scripts/ is one level down)
RUNS_DIR = BASE / "runs"
ALIASES = BASE / "aliases.csv"

RUN_RE = re.compile(r"^\d{8}(_\w+)?$")   # YYYYMMDD, optionally tagged (20261010_uw)


def add_run_arg(ap) -> None:
    """Register --run on a stage's argument parser."""
    ap.add_argument("--run", metavar="YYYYMMDD[_tag]",
                    help="Run folder to work in (default: today). Pass the "
                         "original date to resume a run started earlier.")


def today_id() -> str:
    return f"{date.today():%Y%m%d}"


def run_dir(run: str | None) -> Path:
    """Resolve the run folder — resolve only, never create.

    An explicit --run must already exist: a typo should fail loudly rather than
    silently start an empty run somewhere nobody is looking. Today's folder is
    created by the first stage that actually writes into it, so a run that
    can't start (no companies.txt, say) leaves no empty folder behind.
    """
    if run:
        if not RUN_RE.match(run):
            raise SystemExit(f"--run must be YYYYMMDD[_tag], got {run!r}")
        d = RUNS_DIR / run
        if not d.exists():
            have = ", ".join(p.name for p in sorted(RUNS_DIR.glob("*"))
                             if p.is_dir()) or "none"
            raise SystemExit(f"No run folder {d}. Existing runs: {have}")
        return d
    return RUNS_DIR / today_id()


# Stage subfolders — the same names in every run.
def capture_dir(rd: Path) -> Path:
    return rd / "capture"


def comps_dir(rd: Path) -> Path:
    return rd / "comps"


def md_dir(rd: Path) -> Path:
    return rd / "md"


def scorecards_dir(rd: Path) -> Path:
    return rd / "scorecards"


def factors_dir(rd: Path) -> Path:
    return rd / "scorecards" / "factors"


def companies_file(rd: Path) -> Path:
    return rd / "companies.txt"


def _company_lines(rd: Path) -> list[list[str]]:
    """Parsed companies.txt lines: '#' comments stripped, each line split on
    '|' into trimmed fields — ``Name`` or ``Name | CUSIP``."""
    f = companies_file(rd)
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append([p.strip() for p in line.split("|")])
    return out


def read_companies(rd: Path) -> list[str]:
    """Names for this run, one per line, '#' comments ignored.

    A line may carry the holding's CUSIP after a pipe (``Medline | 58506QAA6``)
    — only the name part drives the FinDox search; the CUSIP is picked up by
    the scorecard stage (read_cusips) for the Bloomberg YTW column.

    A run only has a companies.txt when a list was handed over; when the names
    came up in conversation they are written here at the start of the run so
    the run folder still records its own scope.
    """
    if not companies_file(rd).exists():
        raise SystemExit(
            f"No {companies_file(rd)}.\nCreate the run folder and write this "
            "run's names there, one per line — that file is the run's record "
            "of its own scope.")
    names = [parts[0] for parts in _company_lines(rd) if parts[0]]
    if not names:
        raise SystemExit(f"{companies_file(rd)} has no company names in it.")
    return names


def read_cusips(rd: Path) -> dict[str, str]:
    """requested_name -> CUSIP for lines that carry one. Missing file or
    lines without a CUSIP just mean no entry — never an error, the CUSIP
    column stays blank for those names."""
    return {parts[0]: parts[1] for parts in _company_lines(rd)
            if len(parts) >= 2 and parts[0] and parts[1]}


ALIAS_FIELDS = ["requested_name", "findox_name", "stem", "status",
                "comps_status", "note"]


def load_aliases() -> dict[str, dict]:
    """requested_name -> {findox_name, stem, status, comps_status, note} from
    aliases.csv.

    Optional; missing file just means no hints. Rows accumulate across runs —
    this is the one cross-run file in the project.

    `status` and `comps_status` are separate because access is per-tab, not per
    company: an obligor's tear sheet can be in the subscription while its
    Comparables tab is restricted (Ancestry.com, Hunt Companies). One shared
    column would make a restricted peer table skip the tear sheet too.
    """
    if not ALIASES.exists():
        return {}
    with ALIASES.open(newline="", encoding="utf-8") as f:
        return {r["requested_name"]: r for r in csv.DictReader(f)
                if r.get("requested_name")}


def stem_for(name: str, hint: dict | None = None) -> str:
    """Stable file stem for a company. Reuses the stem recorded in aliases.csv
    when there is one so the same company keeps the same filename run to run."""
    if hint and hint.get("stem"):
        return hint["stem"]
    return re.sub(r"[^\w\-. ]", "_", name) + "_octus_tearsheet"


def record_alias(name: str, findox_name: str, stem: str, status: str = "",
                 note: str = "", comps_status: str | None = None) -> None:
    """Add or refresh a row in aliases.csv so a resolution learned in this run
    is available to the next one.

    Fields left as None keep whatever the file already recorded, so a stage
    writing one column never blanks another stage's finding.
    """
    rows = load_aliases()
    prev = rows.get(name, {})
    rows[name] = {"requested_name": name, "findox_name": findox_name,
                  "stem": stem, "status": status,
                  "comps_status": (prev.get("comps_status", "")
                                   if comps_status is None else comps_status),
                  "note": note or prev.get("note", "")}
    with ALIASES.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ALIAS_FIELDS, extrasaction="ignore")
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])
