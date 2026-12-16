"""APScheduler lifecycle for the local JobMatch application."""

from datetime import UTC

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import sessionmaker

from jobmatch.database import SessionLocal
from jobmatch.services.scheduled_search import run_scheduled_search_cycle

SCHEDULER_JOB_ID = "jobmatch-automatic-jobicy-search"


def create_automation_scheduler(
    *, session_factory: sessionmaker = SessionLocal
) -> BackgroundScheduler:
    """Create a single-process scheduler that checks persisted settings every minute."""
    scheduler = BackgroundScheduler(timezone=UTC)
    scheduler.add_job(
        run_scheduled_search_cycle,
        trigger=IntervalTrigger(minutes=1, timezone=UTC),
        id=SCHEDULER_JOB_ID,
        name="JobMatch automatic Jobicy search",
        kwargs={"session_factory": session_factory},
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
        replace_existing=True,
    )
    return scheduler
