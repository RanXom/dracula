#!/usr/bin/env python3
"""Render loadgen JSON summaries as a Markdown comparison table.

Usage:
  bench/report.py --title "Run label" raw/*.json > report.md
Each JSON file is a summary produced by loadgen -json. Rows are sorted by label.
"""
import argparse
import json
import sys
from pathlib import Path


def ns_to_ms(value):
    return f"{value / 1_000_000:.3f}"


def row_from_summary(data):
    return {
        "label": data.get("label") or "(unlabeled)",
        "requests": data.get("requests", 0),
        "goodput": data.get("goodput", 0),
        "errors": data.get("errors", 0),
        "rps": data.get("rps", 0.0),
        "goodput_rps": data.get("goodput_rps", 0.0),
        "p50_ms": ns_to_ms(data.get("p50_ns", 0)),
        "p99_ms": ns_to_ms(data.get("p99_ns", 0)),
        "p999_ms": ns_to_ms(data.get("p999_ns", 0)),
        "max_ms": ns_to_ms(data.get("max_ns", 0)),
    }


def render_markdown(title, rows, notes=""):
    lines = [f"# {title}", ""]
    if notes:
        lines += [notes.strip(), ""]
    lines.append("| Label | Requests | Goodput | Errors | RPS | Goodput RPS | p50 ms | p99 ms | p99.9 ms | max ms |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in rows:
        lines.append(
            "| {label} | {requests} | {goodput} | {errors} | {rps:.1f} | {goodput_rps:.1f} | {p50_ms} | {p99_ms} | {p999_ms} | {max_ms} |".format(**row)
        )
    lines.append("")
    return "\n".join(lines)


def load_rows(paths):
    rows = []
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rows.append(row_from_summary(data))
    rows.sort(key=lambda r: r["label"])
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--title", default="Loadgen report")
    parser.add_argument("--notes", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("raw", nargs="+", help="loadgen JSON summary files")
    args = parser.parse_args(argv)
    text = render_markdown(args.title, load_rows(args.raw), args.notes)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
