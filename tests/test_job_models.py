from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import (
    JobMatchResult,
    JobPosting,
    JobSource,
    Profile,
    SearchRun,
)


def test_job_domain_tables_are_created_in_sqlite() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    table_names = set(inspect(engine).get_table_names())

    assert {
        "profiles",
        "job_sources",
        "job_postings",
        "search_runs",
        "job_match_results",
    }.issubset(table_names)


def test_source_is_disabled_and_pending_review_by_default() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        source = JobSource(
            name="Candidate API",
            access_method="api",
            base_url="https://api.example.com",
            documentation_url="https://docs.example.com",
            terms_url="https://example.com/terms",
            robots_url="https://api.example.com/robots.txt",
        )
        session.add(source)
        session.commit()

        stored_source = session.get(JobSource, source.id)

        assert stored_source is not None
        assert stored_source.enabled is False
        assert stored_source.compliance_status == "pending_review"


def test_vacancy_and_search_run_can_be_persisted() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        source = JobSource(
            name="Approved API",
            access_method="api",
            base_url="https://api.example.com",
            documentation_url="https://docs.example.com",
            terms_url="https://example.com/terms",
            robots_url="https://api.example.com/robots.txt",
            enabled=True,
            compliance_status="approved",
        )
        session.add(source)
        session.flush()

        posting = JobPosting(
            source_id=source.id,
            external_id="job-100",
            duplicate_fingerprint="a" * 64,
            title="Python Developer",
            company_name="Example Company",
            job_url="https://example.com/jobs/100",
            technologies=["Python", "FastAPI"],
            activities=["API development"],
            locations=["Remote"],
        )
        run = SearchRun(
            source_id=source.id,
            triggered_by="manual",
            status="completed",
            records_received=1,
            postings_created=1,
        )
        session.add_all([posting, run])
        session.commit()

        stored_posting = session.get(JobPosting, posting.id)
        stored_run = session.get(SearchRun, run.id)

        assert stored_posting is not None
        assert stored_posting.availability_status == "unknown"
        assert stored_posting.recruiter_signal_status == "unknown"
        assert stored_run is not None
        assert stored_run.triggered_by == "manual"


def test_match_result_persists_compatibility_breakdown() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        profile = Profile(
            github_url="https://github.com/example",
            career_goal="Backend developer",
            desired_level="junior",
            work_mode="remote",
            locations="Remote",
            priorities="Learning",
            resume_original_name="resume.pdf",
            resume_stored_name="abc123.pdf",
        )
        source = JobSource(
            name="Source",
            access_method="api",
            base_url="https://api.example.com",
            documentation_url="https://docs.example.com",
            terms_url="https://example.com/terms",
            robots_url="https://api.example.com/robots.txt",
        )
        session.add_all([profile, source])
        session.flush()

        posting = JobPosting(
            source_id=source.id,
            external_id="job-200",
            duplicate_fingerprint="b" * 64,
            title="Junior Python Developer",
            company_name="Example Company",
            job_url="https://example.com/jobs/200",
        )
        session.add(posting)
        session.flush()

        result = JobMatchResult(
            profile_id=profile.id,
            job_posting_id=posting.id,
            score=87.5,
            criterion_scores={"technologies": {"score": 90, "weight": 35}},
            requirements_met=["Python"],
            requirements_missing=["Kubernetes"],
            explanation="Boa compatibilidade.",
        )
        session.add(result)
        session.commit()

        stored_result = session.get(JobMatchResult, result.id)

        assert stored_result is not None
        assert float(stored_result.score) == 87.5
        assert stored_result.requirements_missing == ["Kubernetes"]
