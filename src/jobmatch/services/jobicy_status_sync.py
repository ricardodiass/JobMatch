"""Refresh the availability of stored Jobicy listings in auditable batches."""

from collections.abc import Callable
from datetime import UTC, datetime
from re import fullmatch
from time import sleep as sleep_seconds
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobmatch.models import (
    AutomationSettings,
    AvailabilityCheckRun,
    JobPosting,
    JobSource,
)
from jobmatch.services.jobicy_status_adapter import (
    JobicyStatusBatch,
    fetch_jobicy_statuses,
)
from jobmatch.services.source_policy import ensure_source_collection_allowed

_BATCH_SIZE = 100


def _source_policy_data(source: JobSource) -> dict[str, Any]:
    return {
        "name": source.name,
        "access_method": source.access_method,
        "base_url": source.base_url,
        "enabled": source.enabled,
        "compliance_status": source.compliance_status,
        "documentation_url": source.documentation_url,
        "terms_url": source.terms_url,
        "robots_url": source.robots_url,
        "robots_target_url": source.robots_target_url,
        "robots_check_status": source.robots_check_status,
        "robots_checked_at": source.robots_checked_at,
        "robots_checked_path": source.robots_checked_path,
        "terms_reviewed_at": source.terms_reviewed_at,
        "last_compliance_check_at": source.last_compliance_check_at,
        "status_robots_target_url": source.status_robots_target_url,
        "status_robots_check_status": source.status_robots_check_status,
        "status_robots_checked_at": source.status_robots_checked_at,
        "status_robots_checked_path": source.status_robots_checked_path,
    }


def _ensure_status_collection_allowed(
    source: JobSource,
    *,
    now: datetime,
) -> dict[str, Any]:
    policy = _source_policy_data(source)
    ensure_source_collection_allowed(policy, now=now)

    status_policy = dict(policy)
    status_policy.update(
        {
            "robots_target_url": source.status_robots_target_url,
            "robots_check_status": source.status_robots_check_status,
            "robots_checked_at": source.status_robots_checked_at,
            "robots_checked_path": source.status_robots_checked_path,
        }
    )
    ensure_source_collection_allowed(status_policy, now=now)
    return policy


def ensure_jobicy_status_collection_allowed(
    source: JobSource,
    *,
    now: datetime | None = None,
) -> None:
    """Validate both feed and status endpoint policy before enabling auto-checks."""
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    _ensure_status_collection_allowed(source, now=current_time)


def refresh_jobicy_availability(
    session: Session,
    *,
    now: datetime | None = None,
    fetcher: Callable[..., JobicyStatusBatch] = fetch_jobicy_statuses,
    sleeper: Callable[[float], None] = sleep_seconds,
    batch_size: int = _BATCH_SIZE,
) -> AvailabilityCheckRun:
    """Check stored numeric Jobicy IDs, preserving unknown as unconfirmed.

    All batches are fetched before any vacancy is changed. A failed batch therefore
    leaves stored availability untouched, while the audit run records the failure.
    """
    if not 1 <= batch_size <= _BATCH_SIZE:
        raise ValueError(f"batch_size deve estar entre 1 e {_BATCH_SIZE}.")
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)

    source = session.scalar(select(JobSource).where(JobSource.name == "Jobicy"))
    if source is None:
        raise ValueError("A fonte Jobicy não está cadastrada no catálogo.")
    source_policy = _ensure_status_collection_allowed(source, now=current_time)

    postings = session.scalars(
        select(JobPosting)
        .where(JobPosting.source_id == source.id)
        .order_by(JobPosting.id)
    ).all()

    postings_by_external_id: dict[str, JobPosting] = {}
    skipped_count = 0
    for posting in postings:
        external_id = str(posting.external_id)
        if not external_id.isascii() or fullmatch(r"[0-9]+", external_id) is None:
            skipped_count += 1
            continue
        normalized_id = str(int(external_id))
        if int(normalized_id) <= 0 or normalized_id in postings_by_external_id:
            skipped_count += 1
            continue
        postings_by_external_id[normalized_id] = posting

    requested_ids = list(postings_by_external_id)
    run = AvailabilityCheckRun(
        source_id=source.id,
        status="running",
        requested_count=len(requested_ids),
        skipped_count=skipped_count,
        started_at=current_time,
    )
    session.add(run)
    session.commit()
    run_id = run.id

    try:
        checked_statuses: dict[str, tuple[str, datetime]] = {}
        batches = [
            requested_ids[index : index + batch_size]
            for index in range(0, len(requested_ids), batch_size)
        ]
        for batch_index, batch_ids in enumerate(batches):
            if batch_index:
                sleeper(1.0)
            result = fetcher(source_policy, ids=batch_ids, sleeper=sleeper)
            if not isinstance(result, JobicyStatusBatch):
                raise RuntimeError("O adaptador de status retornou um resultado inválido.")
            if set(result.statuses) != set(batch_ids):
                raise RuntimeError("O adaptador de status retornou IDs incompletos.")
            for external_id, status in result.statuses.items():
                if status not in {"active", "closed", "unknown"}:
                    raise RuntimeError("O adaptador retornou um estado de vaga inválido.")
                checked_statuses[external_id] = (status, result.checked_at)

        counts = {"active": 0, "closed": 0, "unknown": 0}
        for external_id, (status, checked_at) in checked_statuses.items():
            posting = postings_by_external_id[external_id]
            posting.availability_status = status
            posting.last_verified_at = checked_at
            posting.availability_evidence = (
                f"Jobicy public status API returned '{status}' at {checked_at.isoformat()}."
            )
            counts[status] += 1

        stored_run = session.get(AvailabilityCheckRun, run_id)
        if stored_run is None:
            raise RuntimeError("O registro da verificação de disponibilidade desapareceu.")
        stored_run.status = "completed"
        stored_run.checked_count = len(checked_statuses)
        stored_run.active_count = counts["active"]
        stored_run.closed_count = counts["closed"]
        stored_run.unknown_count = counts["unknown"]
        stored_run.finished_at = datetime.now(UTC)
        automation = session.get(AutomationSettings, 1)
        if automation is not None:
            automation.last_availability_check_at = stored_run.finished_at
            automation.availability_last_run_status = "completed"
            automation.availability_last_run_summary = (
                f"{stored_run.checked_count} vaga(s) verificadas; "
                f"{stored_run.active_count} ativa(s), "
                f"{stored_run.closed_count} encerrada(s), "
                f"{stored_run.unknown_count} sem confirmação e "
                f"{stored_run.skipped_count} ignorada(s)."
            )
        session.commit()
        return stored_run
    except Exception as exc:
        session.rollback()
        stored_run = session.get(AvailabilityCheckRun, run_id)
        if stored_run is not None:
            stored_run.status = "failed"
            stored_run.error_message = str(exc)[:2000]
            stored_run.finished_at = datetime.now(UTC)
        automation = session.get(AutomationSettings, 1)
        if automation is not None:
            automation.availability_last_run_status = "failed"
            automation.availability_last_run_summary = str(exc)[:1000]
        session.commit()
        raise
