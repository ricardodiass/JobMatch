from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import JobSource
from jobmatch.services.source_catalog import load_source_catalog, seed_candidate_sources


def test_candidate_catalog_contains_only_supported_sources() -> None:
    sources = load_source_catalog()
    names = {source["name"] for source in sources}

    assert names == {
        "Arbeitnow",
        "CIEE",
        "Empregando Brasil",
        "Himalayas",
        "Huork",
        "Jobicy",
        "Remote OK",
        "We Work Remotely",
    }
    ciee = next(source for source in sources if source["name"] == "CIEE")
    assert ciee["access_method"] == "api"
    assert ciee["robots_target_url"] == ""
    assert ciee["compliance_status"] == "pending_institutional_access"

    empregando = next(source for source in sources if source["name"] == "Empregando Brasil")
    assert empregando["access_method"] == "xml"
    assert empregando["robots_target_url"] == (
        "https://empregandobrasil.com.br/feeds/partners/jobs.xml"
    )


def test_new_api_sources_are_manual_candidates_and_start_disabled() -> None:
    sources = {source["name"]: source for source in load_source_catalog()}

    expected = {
        "Huork": (
            "https://www.huork.com/api/jobs/",
            "https://www.huork.com/robots.txt",
            "https://www.huork.com/terms-of-use/?lang=pt-br",
        ),
        "Himalayas": (
            "https://himalayas.app/jobs/api/search",
            "https://himalayas.app/robots.txt",
            "https://himalayas.app/docs/remote-jobs-api",
        ),
        "Arbeitnow": (
            "https://www.arbeitnow.com/api/job-board-api",
            "https://www.arbeitnow.com/robots.txt",
            "https://www.arbeitnow.com/terms",
        ),
    }
    for name, (target, robots_url, terms_url) in expected.items():
        source = sources[name]
        assert source["access_method"] == "api"
        assert source["robots_target_url"] == target
        assert source["robots_url"] == robots_url
        assert source["terms_url"] == terms_url
        assert source["compliance_status"] == "pending_robots_review"


def test_seed_candidates_keeps_all_sources_disabled() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        inserted = seed_candidate_sources(session)
        session.commit()

        sources = session.scalars(select(JobSource).order_by(JobSource.name)).all()

        assert inserted == 8
        assert len(sources) == 8
        assert all(source.enabled is False for source in sources)
        assert all(source.last_compliance_check_at is None for source in sources)


def test_seeding_does_not_overwrite_an_existing_review() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        session.add(
            JobSource(
                name="Jobicy",
                access_method="api",
                base_url="https://jobicy.com/api/jobs",
                documentation_url="https://jobicy.com/jobs-rss-feed",
                terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
                robots_url="https://jobicy.com/robots.txt",
                robots_target_url="https://jobicy.com/api/jobs",
                enabled=False,
                compliance_status="pending_robots_review",
                compliance_notes="Revisado pelo usuário; aguardando decisão.",
            )
        )
        session.flush()

        inserted = seed_candidate_sources(session)
        session.commit()

        stored = session.scalar(select(JobSource).where(JobSource.name == "Jobicy"))

        assert inserted == 7
        assert stored is not None
        assert stored.compliance_notes == "Revisado pelo usuário; aguardando decisão."
        assert stored.compliance_status == "pending_robots_review"


def test_unlisted_sources_are_retired_without_deleting_history() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        obsolete = JobSource(
            name="Adzuna",
            access_method="api",
            base_url="https://api.adzuna.com/v1/api",
            documentation_url="https://developer.adzuna.com/overview",
            terms_url="https://developer.adzuna.com/docs/terms_of_service",
            robots_url="https://api.adzuna.com/robots.txt",
            enabled=True,
            compliance_status="approved",
            last_compliance_check_at=datetime.now(UTC),
        )
        session.add(obsolete)
        session.flush()
        obsolete_id = obsolete.id

        seed_candidate_sources(session)
        session.commit()

        stored = session.get(JobSource, obsolete_id)
        assert stored is not None
        assert stored.enabled is False
        assert stored.compliance_status == "retired"
        assert stored.last_compliance_check_at is None
        assert "registros históricos preservados" in stored.compliance_notes


def test_changed_endpoint_invalidates_existing_source_review() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    endpoint = "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss"

    with Session(engine) as session:
        source = JobSource(
            name="We Work Remotely",
            access_method="rss",
            base_url="https://weworkremotely.com",
            documentation_url="https://weworkremotely.com/remote-job-rss-feed",
            terms_url="https://weworkremotely.com/terms-and-conditions",
            robots_url="https://weworkremotely.com/robots.txt",
            robots_target_url="https://weworkremotely.com/remote-jobs.rss",
            robots_check_status="allowed",
            robots_checked_at=datetime.now(UTC),
            robots_checked_path="https://weworkremotely.com/remote-jobs.rss",
            enabled=True,
            compliance_status="approved",
            last_compliance_check_at=datetime.now(UTC),
            terms_reviewed_at=datetime.now(UTC),
        )
        session.add(source)
        session.flush()
        source_id = source.id

        seed_candidate_sources(session)
        session.commit()

        stored = session.get(JobSource, source_id)
        assert stored is not None
        assert stored.enabled is False
        assert stored.compliance_status == "pending_robots_review"
        assert stored.robots_target_url == endpoint
        assert stored.robots_check_status == "not_checked"
        assert stored.robots_checked_at is None
        assert stored.last_compliance_check_at is None
        assert stored.terms_reviewed_at is None


def test_jobicy_catalog_defines_a_separate_batch_status_endpoint() -> None:
    sources = load_source_catalog()
    jobicy = next(source for source in sources if source["name"] == "Jobicy")

    assert jobicy["status_robots_target_url"] == "https://jobicy.com/api/jobs/status"


def test_candidate_sources_define_https_robots_targets_when_known() -> None:
    sources = load_source_catalog()

    configured_targets = [
        source["robots_target_url"]
        for source in sources
        if source["robots_target_url"]
    ]
    assert configured_targets
    assert all(target.startswith("https://") for target in configured_targets)
    assert all(source["robots_url"].endswith("/robots.txt") for source in sources)

    ciee = next(source for source in sources if source["name"] == "CIEE")
    assert ciee["robots_target_url"] == ""


def test_unknown_source_records_are_not_retired_automatically() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        custom = JobSource(
            name="Custom Source",
            access_method="api",
            base_url="https://jobs.example.com",
            documentation_url="https://jobs.example.com/docs",
            terms_url="https://jobs.example.com/terms",
            robots_url="https://jobs.example.com/robots.txt",
            robots_target_url="https://jobs.example.com/api/jobs",
            enabled=False,
            compliance_status="pending_robots_review",
            compliance_notes="Fonte de teste.",
        )
        session.add(custom)
        session.flush()
        custom_id = custom.id

        seed_candidate_sources(session)
        session.commit()

        stored = session.get(JobSource, custom_id)
        assert stored is not None
        assert stored.compliance_status == "pending_robots_review"
        assert stored.compliance_notes == "Fonte de teste."
