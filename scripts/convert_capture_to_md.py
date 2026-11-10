#!/usr/bin/env python3
"""
Stage 2: convert captured tear sheet page text to clean markdown.

Input:  runs/<YYYYMMDD>/capture/<stem>.txt   (visible-text captures, see
        capture_tearsheet_html.py — verified 100% content-complete vs the PDF)
Output: runs/<YYYYMMDD>/md/<stem>.md

Deterministic text cleanup — no OCR, no LLM:
  - strips the app chrome above the company header ("Download Starter Pack")
  - dedupes chart labels doubled around a zero-width space ("14.0%​14.0%")
  - joins label-line + tab-delimited value-line pairs into single pipe rows,
    preserving empty cells so column positions never shift
  - joins header blocks (alternating name / bare-tab lines) into one row

Usage
-----
    python scripts/convert_capture_to_md.py                 # today's run
    python scripts/convert_capture_to_md.py --run 20260725  # an earlier run
    python scripts/convert_capture_to_md.py --redo          # reconvert everything
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import runs

CHROME_END = "Download Starter Pack"
_ZWS_DUP = re.compile(r"(\S+)​\1")


def clean_capture(text: str) -> str:
    text = _ZWS_DUP.sub(r"\1", text).replace("​", "")
    lines = text.split("\n")

    # Drop app chrome: content starts at the company-name line right before
    # "Download Starter Pack".
    try:
        i = lines.index(CHROME_END)
        lines = lines[max(i - 1, 0):]
    except ValueError:
        pass  # layout changed; keep everything rather than lose content

    out: list[str] = []
    k = 0
    while k < len(lines):
        line = lines[k]

        # Header block: text line followed by alternating bare-tab / text
        # lines ("(USD in millions)", "\t", "Q1 2025", "\t", ...) -> one row.
        if k + 1 < len(lines) and lines[k + 1] == "\t" and line.strip():
            cells = [line.strip()]
            k += 1
            while k < len(lines) and lines[k] == "\t":
                k += 1
                if k < len(lines) and lines[k].strip():
                    cells.append(lines[k].strip())
                    k += 1
            out.append("| " + " | ".join(cells) + " |")
            continue

        # Value row: a line starting with a tab belongs to the label line
        # just above it. Keep empty cells so positions are stable.
        if line.startswith("\t") and out and out[-1] and not out[-1].startswith("|"):
            label = out.pop()
            cells = [c.strip() for c in line.split("\t")]
            out.append("| " + label + " | " + " | ".join(cells[1:]) + " |")
            k += 1
            continue

        out.append(line.rstrip())
        k += 1

    # Collapse runs of blank lines.
    md: list[str] = []
    for line in out:
        if line == "" and md and md[-1] == "":
            continue
        md.append(line)
    return "\n".join(md).strip() + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Convert page-text captures to markdown (deterministic, no LLM).")
    ap.add_argument("--indir", help="Override the run's capture/ folder.")
    ap.add_argument("--outdir", help="Override the run's md/ folder.")
    ap.add_argument("--redo", action="store_true")
    runs.add_run_arg(ap)
    args = ap.parse_args()

    rd = runs.run_dir(args.run)
    indir = Path(args.indir) if args.indir else runs.capture_dir(rd)
    outdir = Path(args.outdir) if args.outdir else runs.md_dir(rd)
    txts = sorted(indir.glob("*.txt"))
    if not txts:
        print(f"No captures in {indir}")
        return 1
    outdir.mkdir(parents=True, exist_ok=True)

    done = skipped = 0
    for txt in txts:
        dest = outdir / (txt.stem + ".md")
        if not args.redo and dest.exists() and dest.stat().st_mtime >= txt.stat().st_mtime:
            skipped += 1
            continue
        md = clean_capture(txt.read_text(encoding="utf-8"))
        header = (f"<!-- Source: FinDox tear sheet page capture ({txt.name}); "
                  "converted by convert_capture_to_md.py (deterministic, no OCR/LLM) -->\n\n")
        dest.write_text(header + md, encoding="utf-8")
        print(f"  ok    {txt.name} -> {dest.name} ({len(md)} chars)")
        done += 1
    print(f"\n{done} converted, {skipped} already current -> {outdir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
