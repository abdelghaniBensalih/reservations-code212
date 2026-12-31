"""Unit tests for Chantier 06 delivery-event validation, export, and metrics."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
FIXTURE_CSV = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "fixtures"
    / "synthetic_validation_example.csv"
)
sys.path.insert(0, str(SCRIPTS_DIR))

from compare_runs import compare_benchmark_csv  # noqa: E402
from delivery_events import (  # noqa: E402
    ValidationError,
    compute_deployment_frequency,
    evaluate_lead_time,
    load_canonical_csv,
    load_delivery_csv,
    load_event_stream_csv,
    parse_timestamp_utc,
    summarize_lead_times,
)
from export_events import import_k8s_snapshot, load_jenkins_build_adapter  # noqa: E402


class TestDeliveryMetrics(unittest.TestCase):
    def test_synthetic_fixture_v2_is_13_minutes_and_v1_and_v3_excluded(self) -> None:
        loaded = load_delivery_csv(FIXTURE_CSV, strict=True)
        self.assertEqual(loaded.source_format, "canonical")
        self.assertEqual(len(loaded.records), 3)
        self.assertEqual(loaded.errors, [])

        included, excluded = evaluate_lead_time(loaded.records)
        self.assertEqual(len(included), 1)
        self.assertEqual(included[0]["revision"], "V2")
        self.assertEqual(included[0]["leadTimeSeconds"], 780.0)
        self.assertEqual(included[0]["leadTimeMinutes"], 13.0)
        self.assertEqual(included[0]["commitTimestamp"], "2026-12-15T08:20:00Z")
        self.assertEqual(included[0]["readyTimestamp"], "2026-12-15T08:33:00Z")

        excluded_revs = {e["revision"]: e["exclusionReasons"] for e in excluded}
        self.assertIn("V1", excluded_revs)
        self.assertIn("build_not_passed:BUILD_FAILED", excluded_revs["V1"])
        self.assertIn("V3", excluded_revs)
        self.assertIn("deployment_failed", excluded_revs["V3"])

        summary = summarize_lead_times(included)
        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["averageMinutes"], 13.0)

    def test_failed_deployment_excluded_from_frequency_and_lead_time(self) -> None:
        loaded = load_delivery_csv(FIXTURE_CSV, strict=True)
        freq = compute_deployment_frequency(
            loaded.records,
            parse_timestamp_utc("2026-12-15T00:00:00Z"),
            parse_timestamp_utc("2026-12-16T00:00:00Z"),
        )
        self.assertEqual(freq["successfulDeployments"], 1)
        self.assertEqual(freq["deploymentsPerDay"], 1.0)
        self.assertEqual(freq["deploymentsPerWeek"], 7.0)
        self.assertEqual([d["revision"] for d in freq["countedDeployments"]], ["V2"])
        excl_map = {e["revision"]: e["reason"] for e in freq["excludedDeployments"]}
        self.assertEqual(excl_map["V1"], "status_BUILD_FAILED")
        self.assertEqual(excl_map["V3"], "status_DEPLOY_FAILED")

    def test_deployment_frequency_respects_explicit_period_window(self) -> None:
        loaded = load_delivery_csv(FIXTURE_CSV, strict=True)
        # Window ends before V2 reached READY (08:33:00Z)
        freq = compute_deployment_frequency(
            loaded.records,
            parse_timestamp_utc("2026-12-15T00:00:00Z"),
            parse_timestamp_utc("2026-12-15T08:30:00Z"),
        )
        self.assertEqual(freq["successfulDeployments"], 0)
        self.assertEqual(freq["deploymentsPerDay"], 0.0)
        excl_map = {e["revision"]: e["reason"] for e in freq["excludedDeployments"]}
        self.assertEqual(excl_map["V2"], "outside_period")

    def test_duplicate_events_removed_and_conflicts_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "dups.csv"
            p.write_text(
                "projectId,revision,commitSha,commitTimestamp,buildNumber,buildTimestamp,"
                "deploymentTimestamp,readyTimestamp,deploymentStatus\n"
                "p,V2," + "b" * 40 + ",2026-12-15T08:20:00Z,2,2026-12-15T08:25:00Z,"
                "2026-12-15T08:31:00Z,2026-12-15T08:33:00Z,READY\n"
                "p,V2," + "b" * 40 + ",2026-12-15T08:20:00Z,2,2026-12-15T08:25:00Z,"
                "2026-12-15T08:31:00Z,2026-12-15T08:33:00Z,READY\n",
                encoding="utf-8",
            )
            res = load_canonical_csv(p, strict=True)
            self.assertEqual(len(res.records), 1)
            self.assertEqual(res.duplicates_removed, 1)

            # Conflicting commitSha for same (projectId, revision)
            conflict = Path(tmp) / "conflict.csv"
            conflict.write_text(
                "projectId,revision,commitSha,commitTimestamp,buildNumber,buildTimestamp,"
                "deploymentTimestamp,readyTimestamp,deploymentStatus\n"
                "p,V2," + "b" * 40 + ",2026-12-15T08:20:00Z,2,2026-12-15T08:25:00Z,"
                "2026-12-15T08:31:00Z,2026-12-15T08:33:00Z,READY\n"
                "p,V2," + "d" * 40 + ",2026-12-15T08:20:00Z,2,2026-12-15T08:25:00Z,"
                "2026-12-15T08:31:00Z,2026-12-15T08:33:00Z,READY\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValidationError):
                load_canonical_csv(conflict, strict=True)

    def test_missing_timestamps_excluded_from_lead_time(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "missing_ts.csv"
            p.write_text(
                "projectId,revision,commitSha,commitTimestamp,buildNumber,buildTimestamp,"
                "deploymentTimestamp,readyTimestamp,deploymentStatus\n"
                "p,V4," + "4" * 40 + ",,4,2026-12-15T08:25:00Z,"
                "2026-12-15T08:31:00Z,2026-12-15T08:33:00Z,READY\n"
                "p,V5," + "5" * 40 + ",2026-12-15T08:20:00Z,5,2026-12-15T08:25:00Z,"
                "2026-12-15T08:31:00Z,,READY\n",
                encoding="utf-8",
            )
            res = load_canonical_csv(p, strict=True)
            included, excluded = evaluate_lead_time(res.records)
            self.assertEqual(included, [])
            excl_map = {e["revision"]: e["exclusionReasons"] for e in excluded}
            self.assertIn("missing_commitTimestamp", excl_map["V4"])
            self.assertIn("missing_readyTimestamp", excl_map["V5"])

    def test_utc_normalization_and_naive_timestamp_rejection(self) -> None:
        dt_plus1 = parse_timestamp_utc("2026-12-15T09:20:00+01:00")
        dt_minus5 = parse_timestamp_utc("2026-12-15T03:20:00-05:00")
        dt_z = parse_timestamp_utc("2026-12-15T08:20:00Z")
        self.assertEqual(dt_plus1, dt_z)
        self.assertEqual(dt_minus5, dt_z)

        with self.assertRaises(ValidationError):
            parse_timestamp_utc("2026-12-15T08:20:00")

    def test_invalid_columns_sha_and_chronology_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_cols = Path(tmp) / "bad_cols.csv"
            bad_cols.write_text("projectId,revision\np,V1\n", encoding="utf-8")
            with self.assertRaises(ValidationError):
                load_canonical_csv(bad_cols, strict=True)

            bad_sha = Path(tmp) / "bad_sha.csv"
            bad_sha.write_text(
                "projectId,revision,commitSha,commitTimestamp,buildNumber,buildTimestamp,"
                "deploymentTimestamp,readyTimestamp,deploymentStatus\n"
                "p,V1,not-a-sha,2026-12-15T08:00:00Z,1,,,,BUILD_FAILED\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValidationError):
                load_canonical_csv(bad_sha, strict=True)

            bad_order = Path(tmp) / "bad_order.csv"
            bad_order.write_text(
                "projectId,revision,commitSha,commitTimestamp,buildNumber,buildTimestamp,"
                "deploymentTimestamp,readyTimestamp,deploymentStatus\n"
                "p,V2," + "b" * 40 + ",2026-12-15T08:40:00Z,2,2026-12-15T08:25:00Z,"
                "2026-12-15T08:31:00Z,2026-12-15T08:33:00Z,READY\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValidationError):
                load_canonical_csv(bad_order, strict=True)

    def test_event_stream_csv_joins_by_revision_and_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "stream.csv"
            sha_v1 = "1" * 40
            sha_v2 = "2" * 40
            p.write_text(
                "projectId,revision,commitSha,eventType,eventTimestamp,buildNumber,imageDigest\n"
                f"demo,V1,{sha_v1},COMMIT,2026-12-15T09:00:00+01:00,,\n"
                f"demo,V1,{sha_v1},BUILD_KO,2026-12-15T09:04:00+01:00,1,\n"
                f"demo,V2,{sha_v2},COMMIT,2026-12-15T09:20:00+01:00,,\n"
                f"demo,V2,{sha_v2},COMMIT,2026-12-15T09:20:00+01:00,,\n"
                f"demo,V2,{sha_v2},BUILD_OK,2026-12-15T09:25:00+01:00,2,\n"
                f"demo,V2,{sha_v2},DEPLOYMENT,2026-12-15T09:31:00+01:00,2,sha256:{'2'*64}\n"
                f"demo,V2,{sha_v2},READY,2026-12-15T09:33:00+01:00,2,sha256:{'2'*64}\n",
                encoding="utf-8",
            )
            res = load_event_stream_csv(p, strict=True)
            self.assertEqual(res.duplicates_removed, 1)
            included, excluded = evaluate_lead_time(res.records)
            self.assertEqual(len(included), 1)
            self.assertEqual(included[0]["revision"], "V2")
            self.assertEqual(included[0]["leadTimeMinutes"], 13.0)
            self.assertEqual(excluded[0]["revision"], "V1")

    def test_jenkins_json_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            j = Path(tmp) / "jenkins_build.json"
            sha = "a" * 40
            j.write_text(
                json.dumps(
                    {
                        "number": 7,
                        "timestamp": 1797322800000,
                        "duration": 60000,
                        "result": "SUCCESS",
                        "actions": [{"lastBuiltRevision": {"SHA1": sha}}],
                    }
                ),
                encoding="utf-8",
            )
            rec = load_jenkins_build_adapter(j, project_id="code212", revision="V2")
            self.assertEqual(rec.buildNumber, 7)
            self.assertEqual(rec.commitSha, sha)
            self.assertEqual(rec.deploymentStatus, "VERIFIED")
            self.assertEqual(rec.dataSource, "actual_jenkins")

    def test_k8s_importer_leaves_unlinked_commit_and_build_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp) / "k8s.json"
            digest = "sha256:" + "f" * 64
            snap.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "kind": "ReplicaSet",
                                "metadata": {
                                    "name": "reservations-abc123",
                                    "creationTimestamp": "2026-12-30T23:10:00Z",
                                    "labels": {"rollouts-pod-template-hash": "abc123"},
                                    "annotations": {"rollout.argoproj.io/revision": "1"},
                                },
                                "spec": {
                                    "template": {
                                        "spec": {
                                            "containers": [
                                                {"image": f"localhost:5000/app@{digest}"}
                                            ]
                                        }
                                    }
                                },
                                "status": {"readyReplicas": 1},
                            },
                            {
                                "kind": "Event",
                                "involvedObject": {"kind": "Rollout", "name": "reservations"},
                                "reason": "RolloutCompleted",
                                "message": "Rollout completed update to revision 1 (abc123)",
                                "lastTimestamp": "2026-12-30T23:10:05Z",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            records = import_k8s_snapshot(snap)
            self.assertEqual(len(records), 1)
            self.assertIsNone(records[0].commitSha)
            self.assertIsNone(records[0].buildNumber)
            self.assertEqual(records[0].imageDigest, digest)
            self.assertEqual(records[0].deploymentStatus, "READY")

    def test_compare_runs_excludes_warmup_and_failed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bench.csv"
            p.write_text(
                "run,variant,durationSeconds,exitCode,cacheState\n"
                "0,warmup,60.0,0,warm\n"
                "1,baseline,50.0,0,online\n"
                "2,baseline,54.0,0,online\n"
                "3,improved,45.0,0,offline_parallel\n"
                "4,improved,47.0,0,offline_parallel\n"
                "5,improved,10.0,1,offline_parallel\n",
                encoding="utf-8",
            )
            report = compare_benchmark_csv(p)
            self.assertFalse(report["doraLeadTimeSubstitute"])
            self.assertEqual(report["warmupRunsExcluded"], 1)
            self.assertEqual(len(report["failedRunsExcluded"]), 1)
            self.assertEqual(report["baseline"]["runs"]["meanSeconds"], 52.0)
            self.assertEqual(report["improved"]["runs"]["meanSeconds"], 46.0)
            self.assertTrue(report["comparison"]["improvementSupportedByMeasurements"])

    def test_compare_runs_rejects_improvement_when_sbom_parity_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "parity_fail.csv"
            p.write_text(
                "run,variant,durationSeconds,exitCode,testsRun,jarGenerated,sbomGenerated,cacheState\n"
                "1,baseline,22.0,0,16,True,True,online\n"
                "2,improved,18.0,0,16,True,False,offline\n",
                encoding="utf-8",
            )
            report = compare_benchmark_csv(p)
            self.assertFalse(report["outputsEquivalent"])
            self.assertFalse(report["comparison"]["improvementSupportedByMeasurements"])


if __name__ == "__main__":
    unittest.main()
