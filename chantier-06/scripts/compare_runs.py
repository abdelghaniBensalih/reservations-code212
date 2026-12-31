#!/usr/bin/env python3
"""Compare baseline vs improved local Maven benchmark runs reproducibly.

Explicitly keeps local Maven build duration separate from DORA Lead Time for
Changes and Deployment Frequency.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from pathlib import Path
from typing import Any


def _summarize(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "minSeconds": None,
            "medianSeconds": None,
            "meanSeconds": None,
            "maxSeconds": None,
            "stdevSeconds": None,
        }
    return {
        "count": len(values),
        "minSeconds": round(min(values), 3),
        "medianSeconds": round(statistics.median(values), 3),
        "meanSeconds": round(statistics.mean(values), 3),
        "maxSeconds": round(max(values), 3),
        "stdevSeconds": round(statistics.stdev(values), 3) if len(values) > 1 else 0.0,
    }


def compare_benchmark_csv(csv_path: Path, meta_path: Path | None = None) -> dict[str, Any]:
    baseline_durations: list[float] = []
    improved_durations: list[float] = []
    warmup_durations: list[float] = []
    failed_runs: list[dict[str, Any]] = []
    cache_states: dict[str, set[str]] = {"baseline": set(), "improved": set()}
    output_signatures: dict[str, set[tuple[str, str, str]]] = {"baseline": set(), "improved": set()}

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            variant = row["variant"].strip()
            duration = float(row["durationSeconds"])
            exit_code = int(row["exitCode"])
            if exit_code != 0:
                failed_runs.append(
                    {"run": int(row["run"]), "variant": variant, "exitCode": exit_code}
                )
                continue
            sig = (
                row.get("testsRun", ""),
                row.get("jarGenerated", ""),
                row.get("sbomGenerated", ""),
            )
            if variant == "baseline":
                baseline_durations.append(duration)
                cache_states["baseline"].add(row.get("cacheState", ""))
                output_signatures["baseline"].add(sig)
            elif variant == "improved":
                improved_durations.append(duration)
                cache_states["improved"].add(row.get("cacheState", ""))
                output_signatures["improved"].add(sig)
            elif variant == "warmup":
                warmup_durations.append(duration)

    base_stats = _summarize(baseline_durations)
    imp_stats = _summarize(improved_durations)

    outputs_equivalent = (
        output_signatures["baseline"] == output_signatures["improved"]
        and len(output_signatures["baseline"]) <= 1
    )

    delta_mean_s = None
    delta_pct = None
    supported_improvement = None
    if base_stats["meanSeconds"] is not None and imp_stats["meanSeconds"] is not None:
        delta_mean_s = round(imp_stats["meanSeconds"] - base_stats["meanSeconds"], 3)
        delta_pct = round((delta_mean_s / base_stats["meanSeconds"]) * 100.0, 2)
        supported_improvement = (
            outputs_equivalent and imp_stats["meanSeconds"] < base_stats["meanSeconds"]
        )

    meta = json.loads(meta_path.read_text(encoding="utf-8")) if (meta_path and meta_path.is_file()) else {}

    limitations = [
        "Small local sample size (single developer workstation, warm ~/.m2 cache).",
        "Single-module Maven project with Testcontainers PostgreSQL startup dominating mvn verify time.",
        "Does not measure Jenkins queue time, Docker build/push, Argo CD sync, or Kubernetes rollout readiness.",
    ]
    if not outputs_equivalent:
        limitations.insert(
            0,
            "OUTPUT PARITY FAILURE: baseline and improved runs did not produce identical test/JAR/SBOM outputs; speedup must NOT be claimed as an equivalent improvement.",
        )

    return {
        "metricScope": "local_maven_build_only_not_dora_lead_time",
        "doraLeadTimeSubstitute": False,
        "deploymentFrequency": None,
        "deploymentFrequencyReason": (
            "Local Maven builds do not deploy to recette; deployment frequency is computed "
            "separately from verified READY deployment events."
        ),
        "inputCsv": str(csv_path),
        "metadata": meta,
        "warmupRunsExcluded": len(warmup_durations),
        "failedRunsExcluded": failed_runs,
        "outputsEquivalent": outputs_equivalent,
        "baseline": {
            "runs": base_stats,
            "cacheStates": sorted(cache_states["baseline"]),
            "outputSignatures": [
                {"testsRun": s[0], "jarGenerated": s[1], "sbomGenerated": s[2]}
                for s in sorted(output_signatures["baseline"])
            ],
        },
        "improved": {
            "runs": imp_stats,
            "cacheStates": sorted(cache_states["improved"]),
            "outputSignatures": [
                {"testsRun": s[0], "jarGenerated": s[1], "sbomGenerated": s[2]}
                for s in sorted(output_signatures["improved"])
            ],
        },
        "comparison": {
            "meanDeltaSeconds": delta_mean_s,
            "meanDeltaPercent": delta_pct,
            "improvementSupportedByMeasurements": supported_improvement,
        },
        "sampleLimitations": limitations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare baseline vs improved local Maven build benchmark results."
    )
    parser.add_argument("csv_path", type=Path, help="Benchmark CSV produced by benchmark_maven.py")
    parser.add_argument("--meta", type=Path, default=None, help="Optional benchmark metadata JSON")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON report path")
    args = parser.parse_args(argv)

    report = compare_benchmark_csv(args.csv_path, args.meta)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
