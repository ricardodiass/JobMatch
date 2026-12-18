from datetime import UTC, datetime, timedelta

from jobmatch.services.automation_scheduler import (
    AVAILABILITY_SCHEDULER_JOB_ID,
    create_automation_scheduler,
)


def test_daily_availability_scheduler_starts_with_an_immediate_poll() -> None:
    scheduler = create_automation_scheduler()
    scheduler.start(paused=True)
    try:
        job = scheduler.get_job(AVAILABILITY_SCHEDULER_JOB_ID)

        assert job is not None
        assert job.next_run_time is not None
        assert datetime.now(UTC) - timedelta(seconds=5) <= job.next_run_time
        assert job.next_run_time <= datetime.now(UTC) + timedelta(seconds=5)
        assert job.trigger.interval == timedelta(hours=1)
    finally:
        scheduler.shutdown(wait=False)
