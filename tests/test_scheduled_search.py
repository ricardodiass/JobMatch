from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base
from jobmatch.models import AutomationSettings, JobSource, Profile
from jobmatch.services.automation_scheduler import (
    AVAILABILITY_SCHEDULER_JOB_ID,
    SCHEDULER_JOB_ID,
    create_automation_scheduler,
)
from jobmatch.services.scheduled_search import (
    ensure_automation_settings,
    normalize_automation_keywords,
    run_scheduled_search_cycle,
)

NOW = datetime.now(UTC)


@pytest.fixture
def automation_session_factory():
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


def seed_ready_automation(session: Session, *, enabled: bool = True) -> None:
    session.add(
        Profile(
            github_url="https://github.com/example",
            career_goal="Python e infraestrutura",
            desired_level="junior",
            work_mode="remoto",
            locations="Brasil",
            priorities="Python Linux DevOps",
            resume_original_name="cv.pdf",
            resume_stored_name="cv.pdf",
            review_status="approved",
        )
    )
    session.add(
        JobSource(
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
        )
    )
    session.add(
        AutomationSettings(
            id=1,
            enabled=enabled,
            keywords=["python", "devops"],
        )
    )
    session.commit()


def test_automation_settings_are_created_disabled_by_default(
    automation_session_factory,
) -> None:
    with automation_session_factory() as session:
        automation = ensure_automation_settings(session)
        session.commit()

        assert automation.enabled is False
        assert automation.keywords == ["python", "backend", "devops", "linux"]
        assert automation.last_run_status == "never"


def test_keyword_normalization_deduplicates_and_limits_terms() -> None:
    assert normalize_automation_keywords(
        [" Python ", "python", "DevOps", "", "Linux"]
    ) == ["Python", "DevOps", "Linux"]

    with pytest.raises(ValueError, match="entre 1 e 6"):
        normalize_automation_keywords([])

    with pytest.raises(ValueError, match="entre 1 e 6"):
        normalize_automation_keywords(
            ["python", "backend", "devops", "linux", "cloud", "security", "network"]
        )


def test_scheduled_cycle_runs_terms_and_respects_one_hour_interval(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    with automation_session_factory() as session:
        seed_ready_automation(session)

    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text("profile_status: approved\n", encoding="utf-8")
    calls = []
    delays = []

    def fake_runner(session, *, profile_path, filters, source_name, max_pages, now, triggered_by):
        calls.append((source_name, filters["tag"], max_pages, triggered_by))
        return SimpleNamespace(
            status="completed",
            records_received=3,
            postings_created=2,
            postings_updated=1,
        )

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW,
        search_runner=fake_runner,
        sleeper=delays.append,
    )

    assert result == "completed"
    assert calls == [
        ("Jobicy", "python", 2, "scheduled"),
        ("Jobicy", "devops", 2, "scheduled"),
    ]
    assert delays == [1.0]

    with automation_session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.last_run_status == "completed"
        assert automation.last_run_at is not None
        assert automation.last_run_summary == (
            "2/2 consultas concluídas em 1 fonte(s); 6 anúncios recebidos; "
            "4 novos; 2 atualizados; 0 coleta(s) parcial(is); 0 falha(s)."
        )

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW + timedelta(minutes=59),
        search_runner=fake_runner,
        sleeper=lambda _delay: None,
    )
    assert result == "not_due"
    assert len(calls) == 2

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW + timedelta(hours=1, minutes=1),
        search_runner=fake_runner,
        sleeper=lambda _delay: None,
    )
    assert result == "completed"
    assert len(calls) == 4


def test_scheduled_search_resumes_saved_jobicy_cursor(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    from jobmatch.models import SearchRun

    with automation_session_factory() as session:
        seed_ready_automation(session)
        source = session.scalar(select(JobSource).where(JobSource.name == "Jobicy"))
        assert source is not None
        session.add(
            SearchRun(
                source_id=source.id,
                triggered_by="scheduled",
                status="partial",
                query_parameters={
                    "tag": "python",
                    "order": "match",
                    "source_name": "Jobicy",
                    "max_pages": 2,
                },
                cursor_out="opaque-page-3",
            )
        )
        session.commit()

    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text("profile_status: approved\n", encoding="utf-8")
    calls = []

    def fake_runner(session, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            status="completed",
            records_received=0,
            postings_created=0,
            postings_updated=0,
        )

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW + timedelta(hours=2),
        search_runner=fake_runner,
        sleeper=lambda _delay: None,
    )

    assert result == "completed"
    python_call = next(call for call in calls if call["filters"]["tag"] == "python")
    devops_call = next(call for call in calls if call["filters"]["tag"] == "devops")
    assert python_call["start_cursor"] == "opaque-page-3"
    assert "start_cursor" not in devops_call


def test_automatic_search_does_nothing_when_disabled(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    with automation_session_factory() as session:
        seed_ready_automation(session, enabled=False)

    def unexpected_runner(*_args, **_kwargs):
        pytest.fail("A automação desativada não deve consultar fontes externas.")

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=tmp_path / "profile.yaml",
        now=NOW,
        search_runner=unexpected_runner,
        sleeper=lambda _delay: None,
    )

    assert result == "disabled"


def test_automatic_search_is_blocked_when_source_is_not_approved(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    with automation_session_factory() as session:
        seed_ready_automation(session)
        source = session.scalar(select(JobSource).where(JobSource.name == "Jobicy"))
        assert source is not None
        source.enabled = False
        session.commit()

    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text("profile_status: approved\n", encoding="utf-8")

    def unexpected_runner(*_args, **_kwargs):
        pytest.fail("A fonte desabilitada não deve provocar consulta.")

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW,
        search_runner=unexpected_runner,
        sleeper=lambda _delay: None,
    )

    assert result == "blocked"
    with automation_session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.last_run_at is None
        assert automation.last_run_status == "blocked"
        assert automation.enabled is False


def test_automatic_search_pauses_when_approved_profile_file_is_missing(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    with automation_session_factory() as session:
        seed_ready_automation(session)

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=tmp_path / "missing-profile.yaml",
        now=NOW,
        search_runner=lambda *_args, **_kwargs: pytest.fail(
            "Sem o arquivo do perfil, nenhuma fonte deve ser consultada."
        ),
        sleeper=lambda _delay: None,
    )

    assert result == "blocked"
    with automation_session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.enabled is False
        assert automation.last_run_status == "blocked"
        assert "arquivo do perfil aprovado" in automation.last_run_summary


def test_automatic_search_records_partial_failures(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    with automation_session_factory() as session:
        seed_ready_automation(session)

    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text("profile_status: approved\n", encoding="utf-8")
    calls = []

    def fake_runner(session, *, filters, **_kwargs):
        calls.append(filters["tag"])
        if filters["tag"] == "devops":
            raise RuntimeError("API temporariamente indisponível")
        return SimpleNamespace(
            status="completed",
            records_received=1,
            postings_created=1,
            postings_updated=0,
        )

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW,
        search_runner=fake_runner,
        sleeper=lambda _delay: None,
    )

    assert result == "partial"
    assert calls == ["python", "devops"]
    with automation_session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.last_run_status == "partial"
        assert "1 falha(s)" in automation.last_run_summary
        assert "API temporariamente indisponível" in automation.last_run_summary



def test_scheduled_cycle_excludes_manual_only_sources(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    with automation_session_factory() as session:
        seed_ready_automation(session)
        session.add(
            JobSource(
                name="Remote OK",
                access_method="api",
                base_url="https://remoteok.com",
                documentation_url="https://remoteok.com/faq",
                terms_url="https://remoteok.com/legal",
                robots_url="https://remoteok.com/robots.txt",
                robots_target_url="https://remoteok.com/api",
                compliance_status="approved",
                enabled=True,
                last_compliance_check_at=NOW,
                robots_check_status="allowed",
                robots_checked_at=NOW,
                robots_checked_path="https://remoteok.com/api",
                terms_reviewed_at=NOW,
            )
        )
        session.commit()

    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text("profile_status: approved\\n", encoding="utf-8")
    calls = []

    def fake_runner(session, *, filters, source_name, max_pages, **_kwargs):
        calls.append((source_name, filters["tag"], max_pages))
        return SimpleNamespace(
            status="completed",
            records_received=1,
            postings_created=1,
            postings_updated=0,
        )

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW,
        search_runner=fake_runner,
        sleeper=lambda _delay: None,
    )

    assert result == "partial"
    assert calls == [("Jobicy", "python", 2), ("Jobicy", "devops", 2)]
    with automation_session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert "2/2 consultas concluídas em 1 fonte(s)" in automation.last_run_summary
        assert "Fontes habilitadas não consultadas" in automation.last_run_summary
        assert "Remote OK" in automation.last_run_summary



def test_scheduled_cycle_preserves_partial_source_results_in_cycle_status(
    automation_session_factory,
    tmp_path: Path,
) -> None:
    with automation_session_factory() as session:
        seed_ready_automation(session)

    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text("profile_status: approved\n", encoding="utf-8")
    calls = []

    def fake_runner(session, *, filters, **_kwargs):
        calls.append(filters["tag"])
        return SimpleNamespace(
            status="partial" if filters["tag"] == "python" else "completed",
            records_received=2,
            postings_created=1,
            postings_updated=1,
        )

    result = run_scheduled_search_cycle(
        session_factory=automation_session_factory,
        profile_path=profile_path,
        now=NOW,
        search_runner=fake_runner,
        sleeper=lambda _delay: None,
    )

    assert result == "partial"
    assert calls == ["python", "devops"]
    with automation_session_factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.last_run_status == "partial"
        assert "1 coleta(s) parcial(is)" in automation.last_run_summary
        assert "4 anúncios recebidos" in automation.last_run_summary



def test_apscheduler_polls_every_minute_with_one_instance(
    automation_session_factory,
) -> None:
    scheduler = create_automation_scheduler(
        session_factory=automation_session_factory
    )
    job = scheduler.get_job(SCHEDULER_JOB_ID)

    assert job is not None
    assert job.trigger.interval == timedelta(minutes=1)
    assert job.max_instances == 1
    assert job.coalesce is True
    assert job.misfire_grace_time == 60

    availability_job = scheduler.get_job(AVAILABILITY_SCHEDULER_JOB_ID)
    assert availability_job is not None
    assert availability_job.trigger.interval == timedelta(hours=1)
    assert availability_job.max_instances == 1
    assert availability_job.coalesce is True
    assert availability_job.misfire_grace_time == 3600
