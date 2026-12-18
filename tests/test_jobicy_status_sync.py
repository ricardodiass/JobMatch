from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base
from jobmatch.models import (
    AutomationSettings,
    AvailabilityCheckRun,
    JobPosting,
    JobSource,
)
from jobmatch.services.jobicy_status_adapter import JobicyStatusBatch
from jobmatch.services.jobicy_status_sync import refresh_jobicy_availability
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)


@pytest.fixture
def sync_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def approved_source(session: Session, *, status_allowed: bool = True) -> JobSource:
    source = JobSource(
        name="Jobicy",
        access_method="api",
        base_url="https://jobicy.com/api/jobs",
        documentation_url="https://jobicy.com/jobs-rss-feed",
        terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
        robots_url="https://jobicy.com/robots.txt",
        robots_target_url="https://jobicy.com/api/jobs",
        compliance_status="approved",
        enabled=True,
        last_compliance_check_at=NOW,
        robots_check_status="allowed",
        robots_checked_at=NOW,
        robots_checked_path="https://jobicy.com/api/jobs",
        terms_reviewed_at=NOW,
        status_robots_target_url="https://jobicy.com/api/jobs/status",
        status_robots_check_status="allowed" if status_allowed else "not_checked",
        status_robots_checked_at=NOW if status_allowed else None,
        status_robots_checked_path=(
            "https://jobicy.com/api/jobs/status" if status_allowed else None
        ),
    )
    session.add(source)
    session.flush()
    return source


def add_posting(session: Session, source_id: int, external_id: str) -> JobPosting:
    posting = JobPosting(
        source_id=source_id,
        external_id=external_id,
        duplicate_fingerprint=(external_id.encode().hex() * 32)[:64].ljust(64, "0"),
        title=f"Developer {external_id}",
        company_name="Example",
        description="Python",
        job_url=f"https://jobicy.com/jobs/{external_id}",
        technologies=["Python"],
        activities=[],
        education_requirements=[],
        availability_status="unknown",
        raw_payload={},
    )
    session.add(posting)
    session.flush()
    return posting


def test_refresh_updates_active_closed_and_unknown_statuses(sync_session: Session) -> None:
    source = approved_source(sync_session)
    automation = AutomationSettings(id=1, availability_auto_enabled=True)
    sync_session.add(automation)
    active = add_posting(sync_session, source.id, "101")
    closed = add_posting(sync_session, source.id, "202")
    unknown = add_posting(sync_session, source.id, "303")
    sync_session.commit()
    delays = []

    def fake_fetcher(_source, *, ids, sleeper):
        assert ids == ["101", "202", "303"]
        return JobicyStatusBatch(
            checked_at=NOW,
            statuses={"101": "active", "202": "closed", "303": "unknown"},
        )

    run = refresh_jobicy_availability(
        sync_session, now=NOW, fetcher=fake_fetcher, sleeper=delays.append
    )

    assert run.status == "completed"
    assert run.requested_count == 3
    assert run.checked_count == 3
    assert run.active_count == 1
    assert run.closed_count == 1
    assert run.unknown_count == 1
    assert run.skipped_count == 0
    assert active.availability_status == "active"
    assert closed.availability_status == "closed"
    assert unknown.availability_status == "unknown"
    assert active.last_verified_at is not None
    assert "active" in active.availability_evidence
    assert automation.last_availability_check_at is not None
    assert automation.availability_last_run_status == "completed"
    assert "1 ativa(s)" in automation.availability_last_run_summary
    assert delays == []


def test_refresh_requires_separate_status_endpoint_robots_review(sync_session: Session) -> None:
    source = approved_source(sync_session, status_allowed=False)
    add_posting(sync_session, source.id, "101")
    sync_session.commit()
    called = []

    def unexpected_fetcher(*_args, **_kwargs):
        called.append(True)
        pytest.fail("No request is allowed before the status endpoint robots check.")

    with pytest.raises(CollectionBlockedError, match="robots.txt não autorizou"):
        refresh_jobicy_availability(
            sync_session, now=NOW, fetcher=unexpected_fetcher
        )

    assert called == []
    assert sync_session.scalar(select(AvailabilityCheckRun)) is None


def test_refresh_does_not_partially_update_when_a_batch_fails(sync_session: Session) -> None:
    source = approved_source(sync_session)
    first = add_posting(sync_session, source.id, "101")
    second = add_posting(sync_session, source.id, "202")
    sync_session.commit()
    calls = []

    def failing_fetcher(_source, *, ids, sleeper):
        calls.append(ids)
        if len(calls) == 1:
            return JobicyStatusBatch(checked_at=NOW, statuses={"101": "closed"})
        raise RuntimeError("temporarily unavailable")

    # Force two batches without creating 100 fixture postings by exercising a
    # one-item batch size through the service's explicit test seam.
    with pytest.raises(RuntimeError, match="temporarily"):
        refresh_jobicy_availability(
            sync_session,
            now=NOW,
            fetcher=failing_fetcher,
            sleeper=lambda _delay: None,
            batch_size=1,
        )

    assert calls == [["101"], ["202"]]
    assert first.availability_status == "unknown"
    assert second.availability_status == "unknown"
    run = sync_session.scalar(select(AvailabilityCheckRun))
    assert run is not None
    assert run.status == "failed"
    assert "temporarily" in (run.error_message or "")
