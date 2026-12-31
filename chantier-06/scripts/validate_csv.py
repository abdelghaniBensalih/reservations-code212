#!/usr/bin/env python3
"""Validate a delivery-events CSV and calculate commit-to-READY lead time."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from delivery_events import (
    ValidationError,
    evaluate_lead_time,
    load_delivery_csv,
    summarize_lead_times,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a delivery-events CSV (canonical or event-stream) and compute commit-to-READY lead time."
    )
    parser.add_argument("csv_path", type=Path, help="Path to the delivery events CSV file")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail immediately on any invalid row, duplicate conflict, or chronological error",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to write the JSON validation report",
    )
    args = parser.parse_args(argv)

    if not args.csv_path.is_file():
        print(f"ERROR: CSV file not found: {args.csv_path}", file=sys.stderr)
        return 2

    try:
        load_result = load_delivery_csv(args.csv_path, strict=args.strict)
    except ValidationError as exc:
        print(f"VALIDATION FAILED: {exc}", file=sys.stderr)
        return 1

    included, excluded = evaluate_lead_time(load_result.records)
    summary = summarize_lead_times(included)

    report = {
        "inputFile": str(args.csv_path),
        "sourceFormat": load_result.source_format,
        "validRecords": len(load_result.records),
        "duplicatesRemoved": load_result.duplicates_removed,
        "warnings": load_result.warnings,
        "errors": load_result.errors,
        "leadTimeIncluded": included,
        "leadTimeExcluded": excluded,
        "leadTimeSummary": summary,
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 1 if load_result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
