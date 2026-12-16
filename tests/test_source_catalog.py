from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import JobSource
from jobmatch.services.source_catalog import load_source_catalog, seed_candidate_sources


def test_candidate_catalog_contains_documented_sources() -> None:
    sources = load_source_catalog()
    names = {source["name"] for source in sources}

    assert names == {
        "Adzuna",
        "Greenhouse Job Board API",
        "Jobicy",
        "Remotive",
    }


def test_seed_candidates_keeps_all_sources_disabled() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        inserted = seed_candidate_sources(session)
        session.commit()

        sources = session.scalars(select(JobSource).order_by(JobSource.name)).all()

        assert inserted == 4
        assert len(sources) == 4
        assert all(source.enabled is False for source in sources)
        assert all(source.last_compliance_check_at is None for source in sources)


def test_seeding_does_not_overwrite_an_existing_review() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        existing = JobSource(
            name="Adzuna",
            access_method="api",
            base_url="https://api.adzuna.com/v1/api",
            documentation_url="https://developer.adzuna.com/overview",
            terms_url="https://developer.adzuna.com/docs/terms_of_service",
            robots_url="https://api.adzuna.com/robots.txt",
            enabled=False,
            compliance_status="pending_robots_review",
            compliance_notes="Reviewed by user; still pending.",
        )
        session.add(existing)
        session.flush()

        inserted = seed_candidate_sources(session)
        session.commit()

        stored = session.scalar(select(JobSource).where(JobSource.name == "Adzuna"))

        assert inserted == 3
        assert stored is not None
        assert stored.compliance_notes == "Reviewed by user; still pending."


def test_each_candidate_source_defines_an_exact_robots_target() -> None:
    sources = load_source_catalog()

    assert all(source["robots_target_url"].startswith("https://") for source in sources)
    assert all(source["robots_url"].endswith("/robots.txt") for source in sources)



def test_jobicy_catalog_defines_a_separate_batch_status_endpoint() -> None:
    sources = load_source_catalog()
    jobicy = next(source for source in sources if source["name"] == "Jobicy")

    assert jobicy["status_robots_target_url"] == "https://jobicy.com/api/jobs/status"
