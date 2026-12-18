from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base
from jobmatch.models import (
    AutomationSettings,
    AvailabilityCheckRun,
    JobSource,
)
from jobmatch.services.scheduled_availability import run_scheduled_availability_cycle

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        yield factory
    finally:
        engine.dispose()


def _seed(session: Session, *, enabled: bool, status_allowed: bool = True) -> JobSource:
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
    session.add(
        AutomationSettings(
            id=1,
            enabled=False,
            availability_auto_enabled=enabled,
        )
    )
    session.commit()
    return source


def _fake_refresh(calls: list[datetime]):
    def refresh(session: Session, *, now: datetime):
        calls.append(now)
        source = session.query(JobSource).filter_by(name="Jobicy").one()
        run = AvailabilityCheckRun(
            source_id=source.id,
            status="completed",
            requested_count=2,
            checked_count=2,
            active_count=1,
            closed_count=1,
            unknown_count=0,
            skipped_count=0,
            started_at=now,
            finished_at=now,
        )
        session.add(run)
        session.commit()
        return run

    return refresh


def test_daily_availability_cycle_is_disabled_by_default(session_factory) -> None:
    with session_factory() as session:
        _seed(session, enabled=False)

    calls: list[datetime] = []
    result = run_scheduled_availability_cycle(
        session_factory=session_factory,
        now=NOW,
        refresh_runner=_fake_refresh(calls),
    )

    assert result == "disabled"
    assert calls == []


def test_daily_availability_cycle_runs_once_per_24_hours(session_factory) -> None:
    with session_factory() as session:
        _seed(session, enabled=True)

    calls: list[datetime] = []
    refresh = _fake_refresh(calls)
    first = run_scheduled_availability_cycle(
        session_factory=session_factory,
        now=NOW,
        refresh_runner=refresh,
    )
    second = run_scheduled_availability_cycle(
        session_factory=session_factory,
        now=NOW + timedelta(hours=23, minutes=59),
        refresh_runner=refresh,
    )
    third = run_scheduled_availability_cycle(
        session_factory=session_factory,
        now=NOW + timedelta(hours=24, minutes=1),
        refresh_runner=refresh,
    )

    assert first == "completed"
    assert second == "not_due"
    assert third == "completed"
    assert calls == [NOW, NOW + timedelta(hours=24, minutes=1)]

    with session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.availability_auto_enabled is True
        assert automation.availability_last_run_status == "completed"
        assert "2 vaga(s) verificadas" in automation.availability_last_run_summary


def test_daily_availability_cycle_requires_status_endpoint_robots_approval(
    session_factory,
) -> None:
    with session_factory() as session:
        _seed(session, enabled=True, status_allowed=False)

    def unexpected_refresh(*_args, **_kwargs):
        pytest.fail("No automatic availability request is allowed before exact robots approval.")

    result = run_scheduled_availability_cycle(
        session_factory=session_factory,
        now=NOW,
        refresh_runner=unexpected_refresh,
    )

    assert result == "blocked"
    with session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.availability_last_run_status == "blocked"
        assert "robots.txt" in automation.availability_last_run_summary


def test_daily_availability_cycle_records_network_failures(session_factory) -> None:
    with session_factory() as session:
        _seed(session, enabled=True)

    def failing_refresh(*_args, **_kwargs):
        raise RuntimeError("API de status indisponível")

    result = run_scheduled_availability_cycle(
        session_factory=session_factory,
        now=NOW,
        refresh_runner=failing_refresh,
    )

    assert result == "failed"
    with session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.availability_auto_enabled is True
        assert automation.availability_last_run_status == "failed"
        assert "API de status indisponível" in automation.availability_last_run_summary
        assert automation.last_availability_check_at.replace(tzinfo=UTC) == NOW
