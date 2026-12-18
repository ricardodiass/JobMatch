"""Run one daily, opt-in Jobicy availability refresh with an atomic database claim."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobmatch.database import SessionLocal
from jobmatch.models import AvailabilityCheckRun, AutomationSettings, JobSource
from jobmatch.services.jobicy_status_sync import (
    ensure_jobicy_status_collection_allowed,
    refresh_jobicy_availability,
)
from jobmatch.services.scheduled_search import ensure_automation_settings
from jobmatch.services.source_policy import CollectionBlockedError

AVAILABILITY_AUTOMATION_SETTINGS_ID = 1
MINIMUM_AVAILABILITY_INTERVAL = timedelta(hours=24)


def run_scheduled_availability_cycle(
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
    now: datetime | None = None,
    refresh_runner: Callable[..., AvailabilityCheckRun] = refresh_jobicy_availability,
) -> str:
    """Refresh stored Jobicy vacancy status no more than once every 24 hours.

    The feature remains disabled until the user explicitly enables it. The
    feed and its separate status endpoint are both revalidated before the
    atomic claim; the refresh service checks policy again immediately before
    issuing HTTP requests.
    """
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)

    with session_factory() as session:
        automation = ensure_automation_settings(session)
        session.commit()
        if not automation.availability_auto_enabled:
            return "disabled"

        source = session.scalar(select(JobSource).where(JobSource.name == "Jobicy"))
        if source is None:
            automation.availability_last_run_status = "blocked"
            automation.availability_last_run_summary = "Fonte Jobicy não cadastrada."
            session.commit()
            return "blocked"

        try:
            ensure_jobicy_status_collection_allowed(source, now=current_time)
        except CollectionBlockedError as exc:
            automation.availability_last_run_status = "blocked"
            automation.availability_last_run_summary = str(exc)[:1000]
            session.commit()
            return "blocked"

        cutoff = current_time - MINIMUM_AVAILABILITY_INTERVAL
        claim = session.execute(
            update(AutomationSettings)
            .where(
                AutomationSettings.id == AVAILABILITY_AUTOMATION_SETTINGS_ID,
                AutomationSettings.availability_auto_enabled.is_(True),
                or_(
                    AutomationSettings.last_availability_check_at.is_(None),
                    AutomationSettings.last_availability_check_at <= cutoff,
                ),
            )
            .values(
                last_availability_check_at=current_time,
                availability_last_run_status="running",
                availability_last_run_summary=(
                    "Verificação automática de disponibilidade iniciada."
                ),
            )
            .execution_options(synchronize_session=False)
        )
        session.commit()
        if claim.rowcount != 1:
            return "not_due"

    try:
        with session_factory() as refresh_session:
            run = refresh_runner(refresh_session, now=current_time)
            if run.status != "completed":
                raise RuntimeError(
                    "A verificação de disponibilidade não foi concluída com sucesso."
                )
    except Exception as exc:
        with session_factory() as session:
            automation = session.get(
                AutomationSettings, AVAILABILITY_AUTOMATION_SETTINGS_ID
            )
            if automation is not None:
                automation.availability_last_run_status = "failed"
                automation.availability_last_run_summary = str(exc)[:1000]
                session.commit()
        return "failed"

    with session_factory() as session:
        automation = session.get(
            AutomationSettings, AVAILABILITY_AUTOMATION_SETTINGS_ID
        )
        if automation is not None:
            automation.availability_last_run_status = "completed"
            if not automation.availability_last_run_summary:
                automation.availability_last_run_summary = (
                    f"{run.checked_count} vaga(s) verificadas; "
                    f"{run.active_count} ativa(s), {run.closed_count} encerrada(s), "
                    f"{run.unknown_count} sem confirmação."
                )
            session.commit()
    return "completed"
