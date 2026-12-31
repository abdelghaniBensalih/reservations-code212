#!/usr/bin/env python3
"""Read-only exporters for Git history, Jenkins/Maven metadata, and optional K8s snapshots.

Core exports are Kubernetes-independent. The Kubernetes JSON importer reads a
previously captured snapshot file (or stdin) so metric scripts never require a
live cluster.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from delivery_events import (
    DeliveryRecord,
    format_utc,
    parse_timestamp_utc,
    write_canonical_csv,
)


def export_git_commits(
    repo_dir: Path, project_id: str
) -> list[DeliveryRecord]:
    """Export real Git commits in canonical format (build/deploy fields left empty)."""
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), "log", "--all", "--format=%H%x09%cI%x09%s"],
        check=True,
        capture_output=True,
        text=True,
    )
    records: list[DeliveryRecord] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        sha, commit_iso, subject = line.split("\t", 2)
        commit_ts = parse_timestamp_utc(commit_iso, "commitTimestamp")
        short_sha = sha[:7]
        records.append(
            DeliveryRecord(
                projectId=project_id,
                revision=f"git-{short_sha}",
                commitSha=sha.lower(),
                commitTimestamp=commit_ts,
                buildNumber=None,
                buildTimestamp=None,
                deploymentTimestamp=None,
                readyTimestamp=None,
                deploymentStatus="UNKNOWN",
                imageDigest=None,
                dataSource="actual_git",
                notes=f"Real Git commit: {subject}",
            )
        )
    return records


def load_jenkins_build_adapter(
    jenkins_json_path: Path,
    *,
    project_id: str,
    revision: str,
    commit_sha: str | None = None,
    commit_timestamp: str | None = None,
) -> DeliveryRecord:
    """Adapter for Jenkins build API JSON (/job/<name>/<num>/api/json).

    Not executed when Jenkins is unavailable; documented and unit-tested so
    team Jenkins exports plug directly into the canonical CSV schema.
    """
    payload = json.loads(jenkins_json_path.read_text(encoding="utf-8"))
    build_number = int(payload["number"])
    ts_ms = int(payload["timestamp"])
    duration_ms = int(payload.get("duration", 0))
    build_end = datetime.fromtimestamp((ts_ms + duration_ms) / 1000.0, tz=timezone.utc)
    result_str = (payload.get("result") or "").upper()
    status = "VERIFIED" if result_str == "SUCCESS" else "BUILD_FAILED"

    resolved_sha = commit_sha
    if not resolved_sha:
        for action in payload.get("actions", []):
            last_rev = action.get("lastBuiltRevision", {})
            if last_rev.get("SHA1"):
                resolved_sha = last_rev["SHA1"].lower()
                break

    return DeliveryRecord(
        projectId=project_id,
        revision=revision,
        commitSha=resolved_sha.lower() if resolved_sha else None,
        commitTimestamp=parse_timestamp_utc(commit_timestamp, "commitTimestamp"),
        buildNumber=build_number,
        buildTimestamp=build_end,
        deploymentTimestamp=None,
        readyTimestamp=None,
        deploymentStatus=status,
        imageDigest=None,
        dataSource="actual_jenkins",
        notes=f"Imported from Jenkins API JSON (result={result_str or 'UNKNOWN'})",
    )


def import_k8s_snapshot(
    snapshot_path: Path,
    *,
    project_id: str = "reservations-recette",
) -> list[DeliveryRecord]:
    """Read-only importer for a saved Kubernetes JSON list of Rollout/RS/AnalysisRun/Events.

    Strictly preserves original UTC timestamps and immutable image digests.
    Leaves commitSha and buildNumber empty whenever no verified link exists in
    the Kubernetes object annotations/labels.
    """
    data = json.loads(snapshot_path.read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = data.get("items", [])

    replicasets: dict[str, dict[str, Any]] = {}
    analysis_runs: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    for item in items:
        kind = item.get("kind")
        if kind == "ReplicaSet":
            replicasets[item["metadata"]["name"]] = item
        elif kind == "AnalysisRun":
            analysis_runs.append(item)
        elif kind == "Event":
            events.append(item)

    def event_ts(ev: dict[str, Any]) -> str | None:
        return (
            ev.get("lastTimestamp")
            or ev.get("eventTime")
            or ev.get("metadata", {}).get("creationTimestamp")
        )

    def extract_digest(image: str) -> str | None:
        if "@sha256:" in image:
            return "sha256:" + image.split("@sha256:", 1)[1].strip()
        return None

    def extract_verified_annotation(obj: dict[str, Any], *keys: str) -> str | None:
        annotations = obj.get("metadata", {}).get("annotations", {}) or {}
        labels = obj.get("metadata", {}).get("labels", {}) or {}
        for k in keys:
            val = annotations.get(k) or labels.get(k)
            if val and str(val).strip():
                return str(val).strip()
        return None

    events_sorted = sorted(events, key=lambda e: event_ts(e) or "")
    records: list[DeliveryRecord] = []

    # 1. Capture failed Chantier 04 placeholder Deployment if present in events
    placeholder_create = next(
        (
            e
            for e in events_sorted
            if e.get("involvedObject", {}).get("kind") == "Deployment"
            and e.get("reason") == "ScalingReplicaSet"
            and "reservations-576f476946" in (e.get("message") or "")
        ),
        None,
    )
    placeholder_fail = next(
        (
            e
            for e in events_sorted
            if e.get("involvedObject", {}).get("kind") == "Pod"
            and "reservations-576f476946" in (e.get("involvedObject", {}).get("name") or "")
            and e.get("reason") in ("Failed", "InspectFailed")
        ),
        None,
    )
    if placeholder_create:
        fail_msg = placeholder_fail.get("message", "") if placeholder_fail else ""
        records.append(
            DeliveryRecord(
                projectId=project_id,
                revision="deploy-placeholder-576f476946",
                commitSha=None,
                commitTimestamp=None,
                buildNumber=None,
                buildTimestamp=None,
                deploymentTimestamp=parse_timestamp_utc(event_ts(placeholder_create), "deploymentTimestamp"),
                readyTimestamp=None,
                deploymentStatus="DEPLOY_FAILED",
                imageDigest=None,
                dataSource="actual_kubernetes",
                notes=(
                    "Chantier 04 placeholder Deployment failed with InvalidImageName; "
                    f"no commitSha/buildNumber annotation. detail={fail_msg[:120]}"
                ),
            )
        )

    # 2. Build revision-level records from ReplicaSet + AnalysisRun + Rollout events
    # Map rollout revision -> (rs_name, rs_obj) using events first so rev 1 & rev 3
    # (which reused ReplicaSet 74d5c4f75d) are preserved separately.
    rev_to_rs: dict[str, str] = {}
    for ev in events_sorted:
        if ev.get("involvedObject", {}).get("kind") == "Rollout":
            msg = ev.get("message") or ""
            if ev.get("reason") in ("NewReplicaSetCreated", "ScalingReplicaSet", "RolloutCompleted"):
                for rs_name in replicasets:
                    if rs_name in msg and "(revision " in msg:
                        rev_num = msg.split("(revision ", 1)[1].split(")", 1)[0].strip()
                        if rev_num.isdigit():
                            rev_to_rs.setdefault(rev_num, rs_name)

    for ar in analysis_runs:
        rev_num = (ar.get("metadata", {}).get("annotations", {}) or {}).get(
            "rollout.argoproj.io/revision"
        )
        if rev_num and rev_num not in rev_to_rs:
            # AnalysisRun name pattern: <rs_name>-<rev>-<seq>
            ar_name = ar["metadata"]["name"]
            for rs_name in replicasets:
                if ar_name.startswith(rs_name + "-"):
                    rev_to_rs[rev_num] = rs_name
                    break

    for rs_name, rs_obj in replicasets.items():
        rev_num = (rs_obj.get("metadata", {}).get("annotations", {}) or {}).get(
            "rollout.argoproj.io/revision"
        )
        if rev_num and rev_num.isdigit() and rev_num not in rev_to_rs:
            rev_to_rs[rev_num] = rs_name

    for rev_num in sorted(rev_to_rs.keys(), key=lambda x: int(x)):
        rs_name = rev_to_rs[rev_num]
        rs = replicasets[rs_name]
        rs_hash = rs.get("metadata", {}).get("labels", {}).get("rollouts-pod-template-hash", "")
        image = rs["spec"]["template"]["spec"]["containers"][0]["image"]
        digest = extract_digest(image)
        commit_sha = extract_verified_annotation(
            rs,
            "code212.uca.ma/commit-sha",
            "org.opencontainers.image.revision",
        )
        raw_build = extract_verified_annotation(rs, "code212.uca.ma/build-number")
        build_number = int(raw_build) if (raw_build and raw_build.isdigit()) else None

        matching_ars = [
            ar
            for ar in analysis_runs
            if (ar.get("metadata", {}).get("annotations", {}) or {}).get(
                "rollout.argoproj.io/revision"
            )
            == rev_num
        ]
        ar = matching_ars[0] if matching_ars else None
        ar_phase = (ar.get("status", {}) or {}).get("phase") if ar else None

        rev_events = [
            ev
            for ev in events_sorted
            if ev.get("involvedObject", {}).get("kind") == "Rollout"
            and f"revision {rev_num}" in (ev.get("message") or "")
        ]
        start_ev = next(
            (e for e in rev_events if e.get("reason") in ("RolloutUpdated", "NewReplicaSetCreated")),
            None,
        )
        completed_ev = next((e for e in rev_events if e.get("reason") == "RolloutCompleted"), None)
        aborted_ev = next((e for e in rev_events if e.get("reason") == "RolloutAborted"), None)

        deploy_ts_raw: str | None = None
        rs_already_used_earlier = any(
            int(other_rev) < int(rev_num) and other_rs == rs_name
            for other_rev, other_rs in rev_to_rs.items()
        )
        if start_ev:
            deploy_ts_raw = event_ts(start_ev)
        elif not rs_already_used_earlier and rs["metadata"].get("creationTimestamp"):
            deploy_ts_raw = rs["metadata"].get("creationTimestamp")
        elif ar:
            deploy_ts_raw = ar["metadata"].get("creationTimestamp")
        else:
            deploy_ts_raw = rs["metadata"].get("creationTimestamp")

        ready_ts_raw: str | None = None
        status = "DEPLOYING"
        note_parts = [f"k8s_rs={rs_name}", f"hash={rs_hash}"]

        if aborted_ev or ar_phase == "Failed":
            status = "DEPLOY_FAILED"
            note_parts.append("Rollout aborted / AnalysisRun Failed")
            if aborted_ev:
                note_parts.append(f"abortedAt={event_ts(aborted_ev)}")
        elif completed_ev:
            # Prefer SwitchService event when available for rev 1 so traffic-ready is reflected
            switch_ev = next(
                (
                    e
                    for e in events_sorted
                    if e.get("involvedObject", {}).get("kind") == "Rollout"
                    and e.get("reason") == "SwitchService"
                    and "reservations-stable" in (e.get("message") or "")
                    and f"to '{rs_hash}'" in (e.get("message") or "")
                ),
                None,
            )
            ready_ts_raw = event_ts(switch_ev) if switch_ev else event_ts(completed_ev)
            status = "READY"
            note_parts.append(
                f"RolloutCompleted={event_ts(completed_ev)}"
                + (f", SwitchService={event_ts(switch_ev)}" if switch_ev else "")
            )
        elif ar_phase == "Successful" and (rs.get("status", {}) or {}).get("readyReplicas", 0) >= 1:
            ar_done_ev = next(
                (
                    e
                    for e in events_sorted
                    if e.get("involvedObject", {}).get("kind") == "AnalysisRun"
                    and e.get("involvedObject", {}).get("name") == ar["metadata"]["name"]
                    and e.get("reason") == "AnalysisRunSuccessful"
                ),
                None,
            )
            ready_ts_raw = event_ts(ar_done_ev) if ar_done_ev else ar["metadata"].get("creationTimestamp")
            status = "READY"
            note_parts.append(
                f"AnalysisRun={ar['metadata']['name']} Successful; ReplicaSet currently 1/1 Ready"
            )
        elif ar_phase == "Successful":
            status = "VERIFIED"
            ar_done_ev = next(
                (
                    e
                    for e in events_sorted
                    if e.get("involvedObject", {}).get("kind") == "AnalysisRun"
                    and e.get("involvedObject", {}).get("name") == ar["metadata"]["name"]
                    and e.get("reason") == "AnalysisRunSuccessful"
                ),
                None,
            )
            note_parts.append(
                f"AnalysisRun={ar['metadata']['name']} Successful at "
                f"{event_ts(ar_done_ev) if ar_done_ev else 'unknown'}; "
                "no RolloutCompleted event preserved in cluster events before reset"
            )

        if ar:
            for m in (ar.get("status", {}) or {}).get("metricResults", []) or []:
                meas = m.get("measurements") or []
                val = meas[-1].get("value") if meas else None
                note_parts.append(f"{m.get('name')}={m.get('phase')}({val})")

        if not commit_sha:
            note_parts.append("unlinked:no_commitSha_annotation")
        if build_number is None:
            note_parts.append("unlinked:no_buildNumber_annotation")

        records.append(
            DeliveryRecord(
                projectId=project_id,
                revision=f"rollout-rev-{rev_num}-{rs_hash}",
                commitSha=commit_sha.lower() if commit_sha else None,
                commitTimestamp=None,
                buildNumber=build_number,
                buildTimestamp=None,
                deploymentTimestamp=parse_timestamp_utc(deploy_ts_raw, "deploymentTimestamp"),
                readyTimestamp=parse_timestamp_utc(ready_ts_raw, "readyTimestamp"),
                deploymentStatus=status,
                imageDigest=digest,
                dataSource="actual_kubernetes",
                notes="; ".join(note_parts),
            )
        )

    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export real Git commits, Jenkins build JSON, or saved Kubernetes snapshots to canonical CSV."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_git = sub.add_parser("git", help="Export real Git commit history")
    p_git.add_argument("--repo", type=Path, default=Path("."))
    p_git.add_argument("--project-id", default="reservations-code212")
    p_git.add_argument("--output", type=Path, required=True)

    p_jenkins = sub.add_parser("jenkins-json", help="Convert Jenkins build API JSON to canonical CSV")
    p_jenkins.add_argument("--input", type=Path, required=True)
    p_jenkins.add_argument("--project-id", default="reservations-code212")
    p_jenkins.add_argument("--revision", required=True)
    p_jenkins.add_argument("--commit-sha", default=None)
    p_jenkins.add_argument("--commit-timestamp", default=None)
    p_jenkins.add_argument("--output", type=Path, required=True)

    p_k8s = sub.add_parser("k8s-snapshot", help="Import saved Kubernetes JSON snapshot (read-only)")
    p_k8s.add_argument("--input", type=Path, required=True)
    p_k8s.add_argument("--project-id", default="reservations-recette")
    p_k8s.add_argument("--output", type=Path, required=True)

    args = parser.parse_args(argv)

    if args.command == "git":
        records = export_git_commits(args.repo, args.project_id)
    elif args.command == "jenkins-json":
        records = [
            load_jenkins_build_adapter(
                args.input,
                project_id=args.project_id,
                revision=args.revision,
                commit_sha=args.commit_sha,
                commit_timestamp=args.commit_timestamp,
            )
        ]
    elif args.command == "k8s-snapshot":
        records = import_k8s_snapshot(args.input, project_id=args.project_id)
    else:
        return 2

    write_canonical_csv(args.output, records)
    print(f"Exported {len(records)} record(s) to {args.output} at {format_utc(datetime.now(timezone.utc))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
