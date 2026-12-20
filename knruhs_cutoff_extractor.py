"""
knruhs_cutoff_extractor.py  (v2 — multi-round folder mode)

Extracts KNRUHS MBBS closing ranks from one or more official allotment PDFs.

NEW in v2:
  Instead of pointing at a single PDF, you now drop all your round PDFs into
  one folder and run:

      python knruhs_cutoff_extractor.py --folder path/to/your/pdfs

  The script processes every .pdf in that folder, merges the data, and
  produces a single closing_ranks.csv showing the TRUE final closing rank
  across all rounds combined.

WHY MERGE ACROSS ROUNDS?
  Each counselling round (Phase 1, 2, 3, Mop-Up) only admits candidates who
  weren't already admitted in a prior round.  Later rounds sometimes fill
  seats at more lenient ranks than earlier ones — so the actual "last rank
  ever admitted" into a college+category is the maximum rank seen across
  ALL rounds, not just the final round.  This script computes that correctly.

STILL WORKS IN SINGLE-PDF MODE:
  --pdf path/to/one.pdf   — process a single PDF (same as v1)
  --url https://...       — download + process (same as v1)

PHO / CAP seats are still excluded from the regular-merit closing rank.

REQUIREMENTS:
    pip install requests pdfplumber

OUTPUT (in --out directory, default ./output):
  closing_ranks.csv  — one row per college+category → true final closing rank
  all_rows.csv       — every parsed candidate row from every PDF combined
  extraction_log.txt — per-PDF summary (pages, rows, colleges found)
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

try:
    import requests
except ImportError:
    print("Missing dependency. Run: pip install requests pdfplumber", file=sys.stderr)
    sys.exit(1)

try:
    import pdfplumber
except ImportError:
    print("Missing dependency. Run: pip install requests pdfplumber", file=sys.stderr)
    sys.exit(1)


# ── constants ─────────────────────────────────────────────────────────────────

DEFAULT_URL = (
    "https://www.knruhs.telangana.gov.in/uploads/20251028090632KNRUHS%20-%20"
    "MBBS%20ADMISSIONS%20UNDER%20COMPETENT%20AUTHORITY%20QUOTA%20FOR%20THE%20"
    "AY%202025-26%20-%20COLLEGE%20WISE%20ALLOTMENT%20LIST%20IN%20MOP%20UP%20"
    "PHASE%20OF%20COUNSELLING.pdf"
)

CATEGORY_TOKENS = "OC|BCA|BCB|BCC|BCD|BCE|SC1|SC2|SC3|ST|EWS"
COLLEGE_PATTERN = re.compile(r"^COLL\s*::\s*([A-Z0-9]+)\s*-\s*(.+?)\s*$")
ROW_PATTERN     = re.compile(
    rf"^(\d+)\s+(\d+)\s+(.+?)\s+({CATEGORY_TOKENS})\s+([MF])\s+(.*)$"
)


# ── PDF handling ───────────────────────────────────────────────────────────────

def download_pdf(url: str, dest: Path, timeout: int = 60) -> None:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    print(f"Downloading: {url}")
    last_err = None
    for attempt in range(1, 4):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            resp.raise_for_status()
            dest.write_bytes(resp.content)
            print(f"  Saved {len(resp.content):,} bytes → {dest}")
            return
        except requests.RequestException as e:
            last_err = e
            print(f"  Attempt {attempt} failed: {e}")
    raise RuntimeError(
        f"Could not download after 3 attempts. Last error: {last_err}\n"
        "Tip: save the PDF manually in your browser and use --pdf instead."
    )


def extract_text_from_pdf(pdf_path: Path) -> tuple[str, int]:
    """Returns (full_text, page_count)."""
    print(f"  Reading {pdf_path.name} ...", end="", flush=True)
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        n = len(pdf.pages)
        for i, page in enumerate(pdf.pages, 1):
            pages.append(page.extract_text() or "")
            if i % 50 == 0:
                print(f" {i}/{n}", end="", flush=True)
    print(f" done ({n} pages)")
    return "\n".join(pages), n


# ── parsing ────────────────────────────────────────────────────────────────────

def parse_allotment_text(text: str, source_label: str) -> list[dict]:
    """
    Parses one PDF's extracted text into candidate rows.
    source_label  — a short identifier for which round/file this came from
                    (e.g. "phase1.pdf") so rows stay traceable.
    """
    rows = []
    current_code = None
    current_name = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        m = COLLEGE_PATTERN.match(line)
        if m:
            current_code = m.group(1)
            current_name = m.group(2)
            continue

        m = ROW_PATTERN.match(line)
        if m and current_code:
            rank       = int(m.group(1))
            category   = m.group(4)
            adm_detail = m.group(6).strip()
            rows.append({
                "source":       source_label,
                "college_code": current_code,
                "college_name": current_name,
                "rank":         rank,
                "category":     category,
                "is_pho":       "PHO" in adm_detail,
                "is_cap":       "CAP" in adm_detail,
                "adm_details":  adm_detail,
            })

    return rows


# ── closing rank computation ───────────────────────────────────────────────────

def compute_closing_ranks(all_rows: list[dict]) -> dict:
    """
    For each (college_code, college_name, category) key, computes:
      regular  — max rank across ALL rounds, excluding PHO and CAP rows
      pho      — max rank across ALL rounds, PHO rows only
      cap      — max rank across ALL rounds, CAP rows only
      n_regular — total candidate count in regular-merit track across all rounds
      sources  — set of source labels that contributed at least one regular row

    Taking the max across rounds is correct because later rounds sometimes
    fill seats at more lenient ranks, so the true "last rank ever admitted"
    is the worst rank seen in any round.
    """
    result = defaultdict(lambda: {
        "regular": None, "pho": None, "cap": None,
        "n_regular": 0, "sources": set()
    })

    for r in all_rows:
        key = (r["college_code"], r["college_name"], r["category"])
        entry = result[key]

        if r["is_pho"]:
            entry["pho"] = max(entry["pho"] or 0, r["rank"])
        elif r["is_cap"]:
            entry["cap"] = max(entry["cap"] or 0, r["rank"])
        else:
            entry["regular"] = max(entry["regular"] or 0, r["rank"])
            entry["n_regular"] += 1
            entry["sources"].add(r["source"])

    return result


# ── output ─────────────────────────────────────────────────────────────────────

def write_outputs(all_rows: list[dict], closing: dict,
                  out_dir: Path, log_lines: list[str]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. closing_ranks.csv  (the summary table you actually use)
    closing_path = out_dir / "closing_ranks.csv"
    with open(closing_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "college_code", "college_name", "category",
            "closing_rank_regular_merit", "n_candidates_regular_merit",
            "closing_rank_PHO_quota", "closing_rank_CAP_quota",
            "rounds_seen_in",
        ])
        for (code, name, cat), v in sorted(closing.items()):
            w.writerow([
                code, name, cat,
                v["regular"]   if v["regular"] is not None else "",
                v["n_regular"],
                v["pho"]       if v["pho"] is not None else "",
                v["cap"]       if v["cap"] is not None else "",
                "; ".join(sorted(v["sources"])),
            ])
    print(f"  closing_ranks.csv  → {closing_path}")

    # 2. all_rows.csv  (every parsed candidate, all rounds combined)
    all_rows_path = out_dir / "all_rows.csv"
    with open(all_rows_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "source", "college_code", "college_name",
            "rank", "category", "is_pho", "is_cap", "adm_details",
        ])
        w.writeheader()
        for r in all_rows:
            w.writerow(r)
    print(f"  all_rows.csv       → {all_rows_path}")

    # 3. extraction_log.txt  (per-PDF summary for debugging)
    log_path = out_dir / "extraction_log.txt"
    log_path.write_text("\n".join(log_lines), encoding="utf-8")
    print(f"  extraction_log.txt → {log_path}")


# ── main ───────────────────────────────────────────────────────────────────────

def collect_pdf_paths(args) -> list[Path]:
    """
    Returns an ordered list of PDF paths to process, based on CLI args.
    Priority: --folder > --pdf > --url (download).
    """
    if args.folder:
        folder = Path(args.folder)
        if not folder.is_dir():
            print(f"ERROR: --folder path is not a directory: {folder}", file=sys.stderr)
            sys.exit(1)
        pdfs = sorted(folder.glob("*.pdf"))
        if not pdfs:
            print(f"ERROR: No .pdf files found in {folder}", file=sys.stderr)
            sys.exit(1)
        print(f"Found {len(pdfs)} PDF(s) in {folder}:")
        for p in pdfs:
            print(f"  {p.name}")
        return pdfs

    if args.pdf:
        p = Path(args.pdf)
        if not p.exists():
            print(f"ERROR: file not found: {p}", file=sys.stderr)
            sys.exit(1)
        return [p]

    # Fall back to download
    work_dir = Path("knruhs_work")
    work_dir.mkdir(exist_ok=True)
    dest = work_dir / "allotment_downloaded.pdf"
    download_pdf(args.url, dest)
    return [dest]


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Extract KNRUHS MBBS closing ranks from one or more official "
            "allotment PDFs.  The final closing rank is computed as the "
            "worst (highest-numbered) rank admitted across ALL rounds."
        )
    )
    parser.add_argument(
        "--folder", "-f",
        help=(
            "Path to a folder containing your round PDFs.  The script will "
            "process every .pdf file it finds there.  This is the recommended "
            "way to use the script when you have multiple rounds."
        ),
    )
    parser.add_argument(
        "--pdf",
        help="Path to a single PDF (single-round mode, same as v1).",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=(
            "URL to download a single PDF from (single-round mode).  "
            "Ignored when --folder or --pdf is provided."
        ),
    )
    parser.add_argument(
        "--out", "-o",
        default="output",
        help="Output directory for CSV files (default: ./output).",
    )
    args = parser.parse_args()

    pdf_paths = collect_pdf_paths(args)

    all_rows: list[dict] = []
    log_lines: list[str] = [
        "KNRUHS Extractor v2 — Extraction Log",
        "=" * 60,
        f"PDFs processed: {len(pdf_paths)}",
        "",
    ]

    for pdf_path in pdf_paths:
        print(f"\n[{pdf_path.name}]")
        text, n_pages = extract_text_from_pdf(pdf_path)
        rows = parse_allotment_text(text, source_label=pdf_path.name)
        n_colleges = len(set(r["college_code"] for r in rows))
        n_regular  = sum(1 for r in rows if not r["is_pho"] and not r["is_cap"])
        n_pho      = sum(1 for r in rows if r["is_pho"])
        n_cap      = sum(1 for r in rows if r["is_cap"])

        print(f"  Parsed {len(rows):,} rows  "
              f"({n_regular:,} regular-merit, {n_pho:,} PHO, {n_cap:,} CAP)  "
              f"across {n_colleges} colleges")

        log_lines += [
            f"File   : {pdf_path.name}",
            f"Pages  : {n_pages}",
            f"Rows   : {len(rows):,}  "
              f"(regular={n_regular:,}, PHO={n_pho:,}, CAP={n_cap:,})",
            f"Colleges: {n_colleges}",
            "",
        ]

        if len(rows) == 0:
            print(
                f"  WARNING: zero rows parsed from {pdf_path.name}.\n"
                "  The PDF format may differ from KNRUHS's standard layout.\n"
                f"  Check knruhs_work/{pdf_path.stem}_text.txt for the raw "
                "extracted text to investigate."
            )
            # Still save the extracted text so you can inspect it
            dbg = Path("knruhs_work") / f"{pdf_path.stem}_text.txt"
            Path("knruhs_work").mkdir(exist_ok=True)
            dbg.write_text(text, encoding="utf-8")
            log_lines.append(f"WARNING: 0 rows parsed. Raw text saved to {dbg}\n")

        all_rows.extend(rows)

    if not all_rows:
        print("\nERROR: No rows were parsed from any PDF. Nothing to write.")
        sys.exit(1)

    print(f"\nTotal across all PDFs: {len(all_rows):,} rows")
    closing = compute_closing_ranks(all_rows)
    n_college_cat = len(closing)
    print(f"Unique college+category combinations: {n_college_cat:,}")

    log_lines += [
        "=" * 60,
        f"COMBINED TOTALS",
        f"Total rows     : {len(all_rows):,}",
        f"College+cat keys: {n_college_cat:,}",
    ]

    print(f"\nWriting output to ./{args.out}/")
    write_outputs(all_rows, closing, Path(args.out), log_lines)

    print("\nDone.")
    print(f"  → Open {args.out}/closing_ranks.csv for the final cutoff table.")
    print(f"  → The 'rounds_seen_in' column tells you which PDFs contributed "
          "data for each college+category (useful sanity-check).")


if __name__ == "__main__":
    main()
