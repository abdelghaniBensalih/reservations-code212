#!/usr/bin/env python3
"""Calculate commit-to-READY lead time and deployment frequency over an explicit UTC period."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from delivery_events import (
    ValidationError,
    compute_deployment_frequency,
    evaluate_lead_time,
    load_delivery_csv,
    parse_timestamp_utc,
    summarize_lead_times,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compute Chantier 06 lead time and deployment frequency (Kubernetes-independent)."
    )
    parser.add_argument("csv_path", type=Path, help="Canonical or event-stream CSV file")
    parser.add_argument("--start", required=True, help="Explicit period start (ISO 8601 UTC)")
    parser.add_argument("--end", required=True, help="Explicit period end (ISO 8601 UTC)")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON output file")
    args = parser.parse_args(argv)

    if not args.csv_path.is_file():
        print(f"ERROR: CSV file not found: {args.csv_path}", file=sys.stderr)
        return 2

    try:
        period_start = parse_timestamp_utc(args.start, "--start")
        period_end = parse_timestamp_utc(args.end, "--end")
        assert period_start is not None and period_end is not None
        loaded = load_delivery_csv(args.csv_path, strict=False)
        freq = compute_deployment_frequency(loaded.records, period_start, period_end)
    except ValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    included, excluded = evaluate_lead_time(loaded.records)
    report = {
        "inputFile": str(args.csv_path),
        "sourceFormat": loaded.source_format,
        "totalRecords": len(loaded.records),
        "duplicatesRemoved": loaded.duplicates_removed,
        "warnings": loaded.warnings,
        "errors": loaded.errors,
        "leadTime": {
            "metricType": "commit_to_ready_lead_time",
            "summary": summarize_lead_times(included),
            "included": included,
            "excluded": excluded,
        },
        "deploymentFrequency": freq,
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
