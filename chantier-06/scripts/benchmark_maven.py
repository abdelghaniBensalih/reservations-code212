#!/usr/bin/env python3
"""Run reproducible local Maven build timing benchmarks (NOT DORA lead time).

Records Maven/JDK versions, exact command, cache state, exit code, wall-clock
duration, test counts, and SBOM artifact presence for each run.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _capture_tool_version(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    output = (proc.stdout + "\n" + proc.stderr).strip()
    if not output:
        return "unknown"
    return re.sub(r"\x1b\[[0-9;]*m", "", output.splitlines()[0]).strip()


def _read_test_totals(repo_dir: Path) -> tuple[int, int]:
    total_tests = 0
    total_failures = 0
    for folder in ("target/surefire-reports", "target/failsafe-reports"):
        p = repo_dir / folder
        if not p.is_dir():
            continue
        for xml_file in p.glob("TEST-*.xml"):
            root = ET.parse(xml_file).getroot()
            total_tests += int(root.attrib.get("tests", 0))
            total_failures += int(root.attrib.get("failures", 0)) + int(
                root.attrib.get("errors", 0)
            )
    return total_tests, total_failures


def _parse_maven_downloads(log_text: str) -> int:
    return len(re.findall(r"Downloaded from ", log_text))


def _execute_run(
    repo_dir: Path,
    run_id: int,
    variant: str,
    cmd: list[str],
    cache_state: str,
    commit_sha: str,
) -> dict[str, Any]:
    start_utc = datetime.now(timezone.utc)
    t0 = time.monotonic()
    proc = subprocess.run(
        cmd,
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    duration_s = time.monotonic() - t0
    combined_log = proc.stdout + "\n" + proc.stderr
    tests, failures = _read_test_totals(repo_dir)
    bom_exists = (repo_dir / "target" / "bom.json").is_file()
    jar_exists = (repo_dir / "target" / "reservations-1.0.0.jar").is_file()
    return {
        "run": run_id,
        "variant": variant,
        "metricScope": "local_maven_build_only_not_dora_lead_time",
        "commitSha": commit_sha,
        "startedAtUtc": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "durationSeconds": round(duration_s, 3),
        "exitCode": proc.returncode,
        "testsRun": tests,
        "testsFailed": failures,
        "jarGenerated": jar_exists,
        "sbomGenerated": bom_exists,
        "mavenDownloads": _parse_maven_downloads(combined_log),
        "cacheState": cache_state,
        "command": " ".join(cmd),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark baseline vs improved local Maven builds without touching Chantiers 01-03."
    )
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--pairs", type=int, default=3, help="Number of interleaved baseline/improved pairs")
    parser.add_argument("--output-csv", type=Path, required=True)
    parser.add_argument("--output-meta", type=Path, required=True)
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    commit_sha = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    java_version = _capture_tool_version(["java", "-version"])
    mvn_version = _capture_tool_version(["mvn", "-version"])

    baseline_cmd = ["mvn", "-B", "-U", "clean", "verify"]
    improved_cmd = ["mvn", "-B", "clean", "verify"]

    runs: list[dict[str, Any]] = []
    # Warm-up run (excluded from before/after statistics)
    print("Running warm-up: mvn -B clean verify ...", flush=True)
    warmup = _execute_run(
        repo,
        run_id=0,
        variant="warmup",
        cmd=["mvn", "-B", "clean", "verify"],
        cache_state="warm_local_m2_online_default",
        commit_sha=commit_sha,
    )
    runs.append(warmup)
    print(f"  warmup: {warmup['durationSeconds']}s exit={warmup['exitCode']} tests={warmup['testsRun']} sbom={warmup['sbomGenerated']}", flush=True)

    run_id = 1
    for pair in range(1, args.pairs + 1):
        # Alternate execution order across pairs to reduce order/thermal bias
        schedule = (
            [("baseline", baseline_cmd, "warm_local_m2_force_update_online"),
             ("improved", improved_cmd, "warm_local_m2_cached_metadata_online")]
            if pair % 2 == 1
            else [("improved", improved_cmd, "warm_local_m2_cached_metadata_online"),
                  ("baseline", baseline_cmd, "warm_local_m2_force_update_online")]
        )
        for variant, cmd, cache_state in schedule:
            print(f"Running #{run_id} ({variant}): {' '.join(cmd)} ...", flush=True)
            row = _execute_run(repo, run_id, variant, cmd, cache_state, commit_sha)
            runs.append(row)
            print(
                f"  #{run_id} {variant}: {row['durationSeconds']}s "
                f"exit={row['exitCode']} tests={row['testsRun']} downloads={row['mavenDownloads']}",
                flush=True,
            )
            run_id += 1

    args.output_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "run",
        "variant",
        "metricScope",
        "commitSha",
        "startedAtUtc",
        "durationSeconds",
        "exitCode",
        "testsRun",
        "testsFailed",
        "jarGenerated",
        "sbomGenerated",
        "mavenDownloads",
        "cacheState",
        "command",
    ]
    with args.output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(runs)

    meta = {
        "metricScope": "local_maven_build_only_not_dora_lead_time",
        "recordedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commitSha": commit_sha,
        "javaVersion": java_version,
        "mavenVersion": mvn_version,
        "dockerNote": "Testcontainers PostgreSQL 16-alpine runs during JdbcSubmissionRepositoryTest in both variants.",
        "baselineCommand": " ".join(baseline_cmd),
        "baselineCacheState": "warm_local_m2_force_update_online (-U forces remote metadata re-checks on every run)",
        "improvedCommand": " ".join(improved_cmd),
        "improvedCacheState": "warm_local_m2_cached_metadata_online (reuses cached Maven metadata while keeping CycloneDX makeBom active; -o is NOT used because makeBom skips offline)",
        "pairs": args.pairs,
        "warmupExcludedFromStats": True,
        "totalRunsRecorded": len(runs),
    }
    args.output_meta.parent.mkdir(parents=True, exist_ok=True)
    args.output_meta.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
