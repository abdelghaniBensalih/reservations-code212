"""Core library for Chantier 06 delivery event parsing, validation, and metrics.

Uses only the Python standard library and has zero dependency on Kubernetes.
"""

from __future__ import annotations

import csv
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

REQUIRED_COLUMNS: tuple[str, ...] = (
    "projectId",
    "revision",
    "commitSha",
    "commitTimestamp",
    "buildNumber",
    "buildTimestamp",
    "deploymentTimestamp",
    "readyTimestamp",
    "deploymentStatus",
)

OPTIONAL_COLUMNS: tuple[str, ...] = (
    "imageDigest",
    "dataSource",
    "notes",
)

CANONICAL_COLUMNS: tuple[str, ...] = REQUIRED_COLUMNS + OPTIONAL_COLUMNS

EVENT_STREAM_REQUIRED_COLUMNS: tuple[str, ...] = (
    "projectId",
    "revision",
    "commitSha",
    "eventType",
    "eventTimestamp",
)

VALID_STATUSES: frozenset[str] = frozenset(
    {
        "VERIFYING",
        "TO_FIX",
        "VERIFIED",
        "BUILD_FAILED",
        "DEPLOYING",
        "READY",
        "DEPLOY_FAILED",
        "UNKNOWN",
    }
)

COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
IMAGE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

EVENT_TYPE_ALIASES: dict[str, str] = {
    "COMMIT": "COMMIT",
    "BUILD_START": "BUILD_START",
    "BUILD_DEBUT": "BUILD_START",
    "BUILD_OK": "BUILD_OK",
    "BUILD_SUCCESS": "BUILD_OK",
    "BUILD_KO": "BUILD_FAILED",
    "BUILD_FAILED": "BUILD_FAILED",
    "BUILD_FAILURE": "BUILD_FAILED",
    "DEPLOY": "DEPLOYMENT",
    "DEPLOYMENT": "DEPLOYMENT",
    "DEPLOIEMENT": "DEPLOYMENT",
    "DEPLOYING": "DEPLOYMENT",
    "READY": "READY",
    "DEPLOY_FAILED": "DEPLOY_FAILED",
    "ROLLOUT_ABORTED": "DEPLOY_FAILED",
}


class ValidationError(ValueError):
    """Raised when a delivery event file violates the Chantier 06 schema."""


@dataclass(frozen=True)
class DeliveryRecord:
    projectId: str
    revision: str
    commitSha: str | None
    commitTimestamp: datetime | None
    buildNumber: int | None
    buildTimestamp: datetime | None
    deploymentTimestamp: datetime | None
    readyTimestamp: datetime | None
    deploymentStatus: str
    imageDigest: str | None = None
    dataSource: str | None = None
    notes: str | None = None

    def to_csv_row(self) -> dict[str, str]:
        return {
            "projectId": self.projectId,
            "revision": self.revision,
            "commitSha": self.commitSha or "",
            "commitTimestamp": format_utc(self.commitTimestamp),
            "buildNumber": "" if self.buildNumber is None else str(self.buildNumber),
            "buildTimestamp": format_utc(self.buildTimestamp),
            "deploymentTimestamp": format_utc(self.deploymentTimestamp),
            "readyTimestamp": format_utc(self.readyTimestamp),
            "deploymentStatus": self.deploymentStatus,
            "imageDigest": self.imageDigest or "",
            "dataSource": self.dataSource or "",
            "notes": self.notes or "",
        }

    def to_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        for key in (
            "commitTimestamp",
            "buildTimestamp",
            "deploymentTimestamp",
            "readyTimestamp",
        ):
            raw[key] = format_utc(getattr(self, key)) or None
        return raw


@dataclass
class LoadResult:
    records: list[DeliveryRecord] = field(default_factory=list)
    duplicates_removed: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    source_format: str = "canonical"


def parse_timestamp_utc(value: str | None, field_name: str = "timestamp") -> datetime | None:
    """Parse an ISO 8601 timestamp (Z or numeric offset) and convert to UTC.

    Naive timestamps (without timezone info) are rejected so timezone
    inconsistencies cannot silently skew lead-time or frequency calculations.
    """
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None

    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(f"Invalid ISO 8601 timestamp for {field_name}: {text!r}") from exc

    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValidationError(
            f"Timezone offset required for {field_name} (got naive timestamp): {text!r}"
        )
    return dt.astimezone(timezone.utc)


def format_utc(dt: datetime | None) -> str:
    """Format a timezone-aware datetime as canonical ISO 8601 UTC."""
    if dt is None:
        return ""
    utc_dt = dt.astimezone(timezone.utc)
    if utc_dt.microsecond:
        return utc_dt.isoformat().replace("+00:00", "Z")
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text if text else None


def _parse_build_number(value: str | None, row_label: str) -> int | None:
    text = _clean_text(value)
    if text is None:
        return None
    try:
        num = int(text)
    except ValueError as exc:
        raise ValidationError(f"{row_label}: invalid buildNumber {text!r}") from exc
    if num < 1:
        raise ValidationError(f"{row_label}: buildNumber must be >= 1 (got {num})")
    return num


def _normalize_commit_sha(
    value: str | None, row_label: str, *, allow_empty: bool = False
) -> str | None:
    text = _clean_text(value)
    if text is None:
        if allow_empty:
            return None
        raise ValidationError(f"{row_label}: commitSha is required")
    lowered = text.lower()
    if not COMMIT_SHA_RE.match(lowered):
        raise ValidationError(
            f"{row_label}: commitSha must be 40 or 64 hexadecimal chars (got {text!r})"
        )
    return lowered


def _normalize_digest(value: str | None, row_label: str) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    if not IMAGE_DIGEST_RE.match(text):
        raise ValidationError(
            f"{row_label}: imageDigest must match sha256:<64 hex> (got {text!r})"
        )
    return text


def _normalize_status(value: str | None, row_label: str) -> str:
    text = _clean_text(value)
    if text is None:
        raise ValidationError(f"{row_label}: deploymentStatus is required")
    upper = text.upper()
    if upper not in VALID_STATUSES:
        raise ValidationError(
            f"{row_label}: unsupported deploymentStatus {text!r} "
            f"(expected one of {sorted(VALID_STATUSES)})"
        )
    return upper


def _check_chronology(record: DeliveryRecord, row_label: str) -> list[str]:
    issues: list[str] = []
    pairs = [
        ("commitTimestamp", record.commitTimestamp, "buildTimestamp", record.buildTimestamp),
        ("buildTimestamp", record.buildTimestamp, "deploymentTimestamp", record.deploymentTimestamp),
        (
            "deploymentTimestamp",
            record.deploymentTimestamp,
            "readyTimestamp",
            record.readyTimestamp,
        ),
        ("commitTimestamp", record.commitTimestamp, "readyTimestamp", record.readyTimestamp),
    ]
    for first_name, first_val, second_name, second_val in pairs:
        if first_val is not None and second_val is not None and second_val < first_val:
            issues.append(
                f"{row_label}: chronological violation ({second_name} {format_utc(second_val)} "
                f"< {first_name} {format_utc(first_val)})"
            )
    return issues


def load_canonical_csv(
    path: Path,
    *,
    allow_empty_commit: bool = True,
    strict: bool = False,
) -> LoadResult:
    """Load and validate a canonical wide-format delivery-events CSV."""
    result = LoadResult(source_format="canonical")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValidationError(f"{path}: CSV file is empty or missing header row")
        fieldnames = [name.strip() for name in reader.fieldnames if name is not None]
        missing_cols = [col for col in REQUIRED_COLUMNS if col not in fieldnames]
        if missing_cols:
            raise ValidationError(
                f"{path}: missing required columns: {', '.join(missing_cols)}"
            )

        seen_exact: set[tuple[Any, ...]] = set()
        by_key: dict[tuple[str, str], DeliveryRecord] = {}

        for idx, raw_row in enumerate(reader, start=2):
            row = {k.strip(): v for k, v in raw_row.items() if k is not None}
            row_label = f"line {idx}"
            if not any((v or "").strip() for v in row.values()):
                continue

            try:
                project_id = _clean_text(row.get("projectId"))
                revision = _clean_text(row.get("revision"))
                if not project_id:
                    raise ValidationError(f"{row_label}: projectId is required")
                if not revision:
                    raise ValidationError(f"{row_label}: revision is required")

                commit_sha = _normalize_commit_sha(
                    row.get("commitSha"), row_label, allow_empty=allow_empty_commit
                )
                commit_ts = parse_timestamp_utc(row.get("commitTimestamp"), "commitTimestamp")
                build_num = _parse_build_number(row.get("buildNumber"), row_label)
                build_ts = parse_timestamp_utc(row.get("buildTimestamp"), "buildTimestamp")
                deploy_ts = parse_timestamp_utc(
                    row.get("deploymentTimestamp"), "deploymentTimestamp"
                )
                ready_ts = parse_timestamp_utc(row.get("readyTimestamp"), "readyTimestamp")
                status = _normalize_status(row.get("deploymentStatus"), row_label)
                digest = _normalize_digest(row.get("imageDigest"), row_label)
                data_source = _clean_text(row.get("dataSource"))
                notes = _clean_text(row.get("notes"))

                rec = DeliveryRecord(
                    projectId=project_id,
                    revision=revision,
                    commitSha=commit_sha,
                    commitTimestamp=commit_ts,
                    buildNumber=build_num,
                    buildTimestamp=build_ts,
                    deploymentTimestamp=deploy_ts,
                    readyTimestamp=ready_ts,
                    deploymentStatus=status,
                    imageDigest=digest,
                    dataSource=data_source,
                    notes=notes,
                )
            except ValidationError as exc:
                result.errors.append(str(exc))
                if strict:
                    raise
                continue

            exact_sig = (
                rec.projectId,
                rec.revision,
                rec.commitSha,
                rec.commitTimestamp,
                rec.buildNumber,
                rec.buildTimestamp,
                rec.deploymentTimestamp,
                rec.readyTimestamp,
                rec.deploymentStatus,
                rec.imageDigest,
            )
            if exact_sig in seen_exact:
                result.duplicates_removed += 1
                result.warnings.append(
                    f"{row_label}: exact duplicate removed for {rec.projectId}/{rec.revision}"
                )
                continue
            seen_exact.add(exact_sig)

            key = (rec.projectId, rec.revision)
            if key in by_key:
                prev = by_key[key]
                if prev.commitSha and rec.commitSha and prev.commitSha != rec.commitSha:
                    msg = (
                        f"{row_label}: conflicting commitSha for {rec.projectId}/{rec.revision} "
                        f"({prev.commitSha} vs {rec.commitSha})"
                    )
                    result.errors.append(msg)
                    if strict:
                        raise ValidationError(msg)
                    continue
                msg = (
                    f"{row_label}: conflicting duplicate row for {rec.projectId}/{rec.revision}"
                )
                result.errors.append(msg)
                if strict:
                    raise ValidationError(msg)
                continue

            chrono_issues = _check_chronology(rec, row_label)
            if chrono_issues:
                result.errors.extend(chrono_issues)
                if strict:
                    raise ValidationError(chrono_issues[0])
                continue

            by_key[key] = rec
            result.records.append(rec)

    return result


def load_event_stream_csv(path: Path, *, strict: bool = False) -> LoadResult:
    """Load an event-per-row CSV and associate events by (projectId, revision).

    Supported columns: projectId, revision, commitSha, eventType, eventTimestamp,
    and optional buildNumber, imageDigest, dataSource, notes.
    """
    result = LoadResult(source_format="event_stream")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValidationError(f"{path}: CSV file is empty or missing header row")
        fieldnames = [name.strip() for name in reader.fieldnames if name is not None]
        missing_cols = [col for col in EVENT_STREAM_REQUIRED_COLUMNS if col not in fieldnames]
        if missing_cols:
            raise ValidationError(
                f"{path}: missing required event-stream columns: {', '.join(missing_cols)}"
            )

        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        seen_events: set[tuple[Any, ...]] = set()

        for idx, raw_row in enumerate(reader, start=2):
            row = {k.strip(): v for k, v in raw_row.items() if k is not None}
            row_label = f"line {idx}"
            if not any((v or "").strip() for v in row.values()):
                continue
            try:
                project_id = _clean_text(row.get("projectId"))
                revision = _clean_text(row.get("revision"))
                if not project_id or not revision:
                    raise ValidationError(f"{row_label}: projectId and revision are required")
                commit_sha = _normalize_commit_sha(
                    row.get("commitSha"), row_label, allow_empty=True
                )
                raw_type = (_clean_text(row.get("eventType")) or "").upper()
                if raw_type not in EVENT_TYPE_ALIASES:
                    raise ValidationError(f"{row_label}: unknown eventType {raw_type!r}")
                event_type = EVENT_TYPE_ALIASES[raw_type]
                event_ts = parse_timestamp_utc(row.get("eventTimestamp"), "eventTimestamp")
                if event_ts is None:
                    raise ValidationError(f"{row_label}: eventTimestamp is required")
                build_num = _parse_build_number(row.get("buildNumber"), row_label)
                digest = _normalize_digest(row.get("imageDigest"), row_label)
                data_source = _clean_text(row.get("dataSource"))
                notes = _clean_text(row.get("notes"))
            except ValidationError as exc:
                result.errors.append(str(exc))
                if strict:
                    raise
                continue

            sig = (project_id, revision, commit_sha, event_type, event_ts, build_num, digest)
            if sig in seen_events:
                result.duplicates_removed += 1
                result.warnings.append(
                    f"{row_label}: duplicate event removed ({project_id}/{revision} {event_type})"
                )
                continue
            seen_events.add(sig)

            key = (project_id, revision)
            bucket = grouped.setdefault(
                key,
                {
                    "projectId": project_id,
                    "revision": revision,
                    "commitSha": commit_sha,
                    "commitTimestamp": None,
                    "buildNumber": None,
                    "buildTimestamp": None,
                    "deploymentTimestamp": None,
                    "readyTimestamp": None,
                    "deploymentStatus": "VERIFYING",
                    "imageDigest": None,
                    "dataSource": data_source,
                    "notes": [],
                },
            )

            if bucket["commitSha"] and commit_sha and bucket["commitSha"] != commit_sha:
                msg = (
                    f"{row_label}: conflicting commitSha for {project_id}/{revision} "
                    f"({bucket['commitSha']} vs {commit_sha})"
                )
                result.errors.append(msg)
                if strict:
                    raise ValidationError(msg)
                continue
            if not bucket["commitSha"] and commit_sha:
                bucket["commitSha"] = commit_sha

            if build_num is not None:
                bucket["buildNumber"] = build_num
            if digest is not None:
                bucket["imageDigest"] = digest
            if data_source and not bucket["dataSource"]:
                bucket["dataSource"] = data_source
            if notes:
                bucket["notes"].append(notes)

            if event_type == "COMMIT":
                bucket["commitTimestamp"] = event_ts
            elif event_type == "BUILD_OK":
                bucket["buildTimestamp"] = event_ts
                if bucket["deploymentStatus"] not in ("READY", "DEPLOY_FAILED"):
                    bucket["deploymentStatus"] = "VERIFIED"
            elif event_type == "BUILD_FAILED":
                bucket["buildTimestamp"] = event_ts
                bucket["deploymentStatus"] = "BUILD_FAILED"
            elif event_type == "DEPLOYMENT":
                bucket["deploymentTimestamp"] = event_ts
                if bucket["deploymentStatus"] not in ("READY", "DEPLOY_FAILED"):
                    bucket["deploymentStatus"] = "DEPLOYING"
            elif event_type == "READY":
                bucket["readyTimestamp"] = event_ts
                bucket["deploymentStatus"] = "READY"
            elif event_type == "DEPLOY_FAILED":
                bucket["deploymentStatus"] = "DEPLOY_FAILED"

        for bucket in grouped.values():
            rec = DeliveryRecord(
                projectId=bucket["projectId"],
                revision=bucket["revision"],
                commitSha=bucket["commitSha"],
                commitTimestamp=bucket["commitTimestamp"],
                buildNumber=bucket["buildNumber"],
                buildTimestamp=bucket["buildTimestamp"],
                deploymentTimestamp=bucket["deploymentTimestamp"],
                readyTimestamp=bucket["readyTimestamp"],
                deploymentStatus=bucket["deploymentStatus"],
                imageDigest=bucket["imageDigest"],
                dataSource=bucket["dataSource"],
                notes="; ".join(dict.fromkeys(bucket["notes"])) or None,
            )
            chrono_issues = _check_chronology(rec, f"{rec.projectId}/{rec.revision}")
            if chrono_issues:
                result.errors.extend(chrono_issues)
                if strict:
                    raise ValidationError(chrono_issues[0])
                continue
            result.records.append(rec)

    return result


def load_delivery_csv(path: Path, *, strict: bool = False) -> LoadResult:
    """Auto-detect canonical wide-format vs event-stream CSV and load records."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
    if not header:
        raise ValidationError(f"{path}: CSV file is empty or missing header row")
    cols = {c.strip() for c in header}
    if "eventType" in cols and "eventTimestamp" in cols:
        return load_event_stream_csv(path, strict=strict)
    return load_canonical_csv(path, strict=strict)


def write_canonical_csv(path: Path, records: Iterable[DeliveryRecord]) -> None:
    """Write delivery records to canonical CSV format with UTF-8 encoding."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CANONICAL_COLUMNS)
        writer.writeheader()
        for rec in records:
            writer.writerow(rec.to_csv_row())


def evaluate_lead_time(
    records: Iterable[DeliveryRecord],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute commit-to-READY lead time for eligible delivered revisions.

    Returns (included_entries, excluded_entries). Nothing is hardcoded: every
    duration is computed directly from (readyTimestamp - commitTimestamp).
    """
    included: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    for rec in records:
        base = {
            "projectId": rec.projectId,
            "revision": rec.revision,
            "commitSha": rec.commitSha,
            "buildNumber": rec.buildNumber,
            "deploymentStatus": rec.deploymentStatus,
            "commitTimestamp": format_utc(rec.commitTimestamp) or None,
            "buildTimestamp": format_utc(rec.buildTimestamp) or None,
            "deploymentTimestamp": format_utc(rec.deploymentTimestamp) or None,
            "readyTimestamp": format_utc(rec.readyTimestamp) or None,
            "imageDigest": rec.imageDigest,
            "dataSource": rec.dataSource,
        }
        reasons: list[str] = []
        if rec.deploymentStatus == "BUILD_FAILED" or rec.deploymentStatus == "TO_FIX":
            reasons.append(f"build_not_passed:{rec.deploymentStatus}")
        elif rec.deploymentStatus == "DEPLOY_FAILED":
            reasons.append("deployment_failed")
        elif rec.deploymentStatus != "READY":
            reasons.append(f"not_ready:{rec.deploymentStatus}")

        if not rec.commitSha:
            reasons.append("missing_commitSha")
        if rec.commitTimestamp is None:
            reasons.append("missing_commitTimestamp")
        if rec.readyTimestamp is None:
            reasons.append("missing_readyTimestamp")

        if reasons:
            base["exclusionReasons"] = reasons
            excluded.append(base)
            continue

        assert rec.commitTimestamp is not None and rec.readyTimestamp is not None
        delta_seconds = (rec.readyTimestamp - rec.commitTimestamp).total_seconds()
        if delta_seconds < 0:
            base["exclusionReasons"] = ["negative_lead_time"]
            excluded.append(base)
            continue

        base["leadTimeSeconds"] = round(delta_seconds, 3)
        base["leadTimeMinutes"] = round(delta_seconds / 60.0, 4)
        included.append(base)

    return included, excluded


def compute_deployment_frequency(
    records: Iterable[DeliveryRecord],
    period_start: datetime,
    period_end: datetime,
) -> dict[str, Any]:
    """Calculate successful READY deployment frequency over an explicit UTC window.

    Uses half-open interval [period_start, period_end] inclusive on both ends
    so explicit timestamp boundaries behave intuitively and deterministically.
    """
    start_utc = period_start.astimezone(timezone.utc)
    end_utc = period_end.astimezone(timezone.utc)
    if end_utc <= start_utc:
        raise ValidationError("period_end must be strictly after period_start")

    period_seconds = (end_utc - start_utc).total_seconds()
    period_hours = period_seconds / 3600.0
    period_days = period_seconds / 86400.0

    counted: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    for rec in records:
        if rec.deploymentStatus != "READY":
            excluded.append(
                {
                    "projectId": rec.projectId,
                    "revision": rec.revision,
                    "reason": f"status_{rec.deploymentStatus}",
                }
            )
            continue
        if rec.readyTimestamp is None:
            excluded.append(
                {
                    "projectId": rec.projectId,
                    "revision": rec.revision,
                    "reason": "missing_readyTimestamp",
                }
            )
            continue
        ready_utc = rec.readyTimestamp.astimezone(timezone.utc)
        if not (start_utc <= ready_utc <= end_utc):
            excluded.append(
                {
                    "projectId": rec.projectId,
                    "revision": rec.revision,
                    "reason": "outside_period",
                    "readyTimestamp": format_utc(ready_utc),
                }
            )
            continue
        counted.append(
            {
                "projectId": rec.projectId,
                "revision": rec.revision,
                "commitSha": rec.commitSha,
                "imageDigest": rec.imageDigest,
                "readyTimestamp": format_utc(ready_utc),
                "dataSource": rec.dataSource,
            }
        )

    count = len(counted)
    return {
        "periodStartUtc": format_utc(start_utc),
        "periodEndUtc": format_utc(end_utc),
        "periodDurationHours": round(period_hours, 4),
        "periodDurationDays": round(period_days, 6),
        "successfulDeployments": count,
        "deploymentsPerDay": round(count / period_days, 4),
        "deploymentsPerWeek": round((count / period_days) * 7.0, 4),
        "countedDeployments": counted,
        "excludedDeployments": excluded,
    }


def summarize_lead_times(included: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute descriptive statistics for included lead-time measurements."""
    if not included:
        return {
            "count": 0,
            "minMinutes": None,
            "medianMinutes": None,
            "averageMinutes": None,
            "maxMinutes": None,
            "minSeconds": None,
            "averageSeconds": None,
            "maxSeconds": None,
        }
    secs = sorted(float(item["leadTimeSeconds"]) for item in included)
    n = len(secs)
    mid = n // 2
    median_s = secs[mid] if n % 2 == 1 else (secs[mid - 1] + secs[mid]) / 2.0
    avg_s = sum(secs) / n
    return {
        "count": n,
        "minSeconds": round(secs[0], 3),
        "averageSeconds": round(avg_s, 3),
        "maxSeconds": round(secs[-1], 3),
        "minMinutes": round(secs[0] / 60.0, 4),
        "medianMinutes": round(median_s / 60.0, 4),
        "averageMinutes": round(avg_s / 60.0, 4),
        "maxMinutes": round(secs[-1] / 60.0, 4),
    }
