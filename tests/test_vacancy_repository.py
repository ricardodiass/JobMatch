from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import JobMatchResult, JobMatchSnapshot, JobPosting, JobSource, Profile
from jobmatch.services.vacancy_repository import (
    upsert_match_result,
    upsert_vacancy,
)

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def make_source(session: Session, name: str) -> JobSource:
    source = JobSource(
        name=name,
        access_method="api",
        base_url="https://api.example.com",
        documentation_url="https://docs.example.com",
        terms_url="https://example.com/terms",
        robots_url="https://api.example.com/robots.txt",
        robots_target_url="https://api.example.com/jobs",
        robots_check_status="allowed",
        robots_checked_at=NOW,
        robots_checked_path="https://api.example.com/jobs",
        robots_check_details="Allowed",
        terms_reviewed_at=NOW,
        compliance_status="approved",
        enabled=True,
        last_compliance_check_at=NOW,
    )
    session.add(source)
    session.flush()
    return source


@pytest.fixture
def db_engine():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def test_upsert_creates_normalized_vacancy(db_engine) -> None:
    with Session(db_engine) as session:
        source = make_source(session, "Source One")
        result = upsert_vacancy(
            session,
            source,
            {
                "external_id": "job-1",
                "title": "Python Developer",
                "company_name": "Example Company",
                "job_url": "https://example.com/jobs/1",
                "technologies": ["Python", "FastAPI"],
                "activities": ["API development"],
                "locations": ["Remote"],
                "salary_min": "5000",
                "salary_max": "7000",
                "availability_status": "active",
            },
            now=NOW,
        )
        session.commit()

        assert result.created is True
        assert result.duplicate_of_id is None
        assert result.posting.availability_status == "active"
        assert result.posting.recruiter_signal_status == "unknown"
        assert result.posting.technologies == ["Python", "FastAPI"]
        assert result.posting.salary_min == Decimal("5000")


def test_same_external_id_updates_existing_vacancy(db_engine) -> None:
    with Session(db_engine) as session:
        source = make_source(session, "Source One")
        payload = {
            "external_id": "job-2",
            "title": "Python Developer",
            "company_name": "Example Company",
            "job_url": "https://example.com/jobs/2",
        }
        first = upsert_vacancy(session, source, payload, now=NOW)
        second = upsert_vacancy(
            session,
            source,
            {**payload, "title": "Python Backend Developer"},
            now=NOW,
        )
        third = upsert_vacancy(
            session,
            source,
            {**payload, "title": "Python Backend Developer"},
            now=NOW,
        )
        session.commit()

        assert first.posting.id == second.posting.id == third.posting.id
        assert first.modified is False
        assert second.created is False
        assert second.modified is True
        assert third.created is False
        assert third.modified is False
        assert second.posting.title == "Python Backend Developer"
        stored = session.scalar(
            select(JobPosting).where(JobPosting.source_id == source.id)
        )
        assert stored is not None


def test_unknown_collection_does_not_erase_verified_availability(db_engine) -> None:
    with Session(db_engine) as session:
        source = make_source(session, "Source One")
        payload = {
            "external_id": "job-verified",
            "title": "Python Developer",
            "job_url": "https://example.com/jobs/verified",
            "availability_status": "closed",
            "availability_evidence": "A página oficial informa que a vaga foi encerrada.",
        }
        posting = upsert_vacancy(session, source, payload, now=NOW).posting
        posting.last_verified_at = NOW
        session.flush()

        refreshed = upsert_vacancy(
            session,
            source,
            {**payload, "availability_status": "unknown", "availability_evidence": None},
            now=NOW,
        )
        session.commit()

        assert refreshed.posting.availability_status == "closed"
        assert refreshed.posting.availability_evidence == payload["availability_evidence"]
        assert refreshed.posting.last_verified_at == NOW.replace(tzinfo=None)


def test_duplicate_vacancy_from_another_source_is_linked(db_engine) -> None:
    with Session(db_engine) as session:
        source_one = make_source(session, "Source One")
        source_two = make_source(session, "Source Two")
        first = upsert_vacancy(
            session,
            source_one,
            {
                "external_id": "source-one-1",
                "title": "Python Developer",
                "company_name": "Example",
                "job_url": "https://example.com/jobs/77?utm_source=one",
            },
            now=NOW,
        )
        second = upsert_vacancy(
            session,
            source_two,
            {
                "external_id": "source-two-77",
                "title": "Backend Engineer",
                "company_name": "Another display name",
                "job_url": "https://example.com/jobs/77?ref=source-two",
            },
            now=NOW,
        )
        session.commit()

        assert second.duplicate_of_id == first.posting.id
        assert second.posting.duplicate_of_id == first.posting.id


def test_cross_source_vacancy_with_different_url_is_linked_as_duplicate(db_engine) -> None:
    with Session(db_engine) as session:
        source_one = make_source(session, "Source One")
        source_two = make_source(session, "Source Two")
        original = upsert_vacancy(
            session,
            source_one,
            {
                "external_id": "opening-1",
                "title": "Analista de Infraestrutura Júnior",
                "company_name": "Empresa Exemplo S.A.",
                "job_url": "https://jobs-one.example.com/opening/1",
                "location_label": "Brasília - DF",
                "published_at": "2026-12-10T09:00:00Z",
            },
            now=NOW,
        )
        duplicate = upsert_vacancy(
            session,
            source_two,
            {
                "external_id": "opening-2",
                "title": "Analista de Infraestrutura",
                "company_name": "Empresa Exemplo",
                "job_url": "https://jobs-two.example.com/vagas/2",
                "location_label": "Brasilia DF, Brasil",
                "published_at": "2026-12-17T10:00:00Z",
            },
            now=NOW,
        )
        session.commit()

        assert duplicate.duplicate_of_id == original.posting.id


def test_disabled_source_cannot_import_vacancies(db_engine) -> None:
    with Session(db_engine) as session:
        source = make_source(session, "Disabled Source")
        source.enabled = False

        with pytest.raises(RuntimeError, match="coleta desativada"):
            upsert_vacancy(
                session,
                source,
                {
                    "external_id": "job-3",
                    "title": "Python Developer",
                    "job_url": "https://example.com/jobs/3",
                },
                now=NOW,
            )


@pytest.mark.parametrize(
    "payload",
    [
        {"external_id": "job-4", "title": "No URL"},
        {
            "external_id": "job-5",
            "title": "Invalid Salary",
            "job_url": "https://example.com/jobs/5",
            "salary_min": "9000",
            "salary_max": "5000",
        },
        {
            "external_id": "job-6",
            "title": "Invalid Link",
            "job_url": "javascript:alert(1)",
        },
    ],
)
def test_invalid_vacancy_payload_is_rejected(db_engine, payload: dict) -> None:
    with Session(db_engine) as session:
        source = make_source(session, "Source One")

        with pytest.raises(ValueError):
            upsert_vacancy(session, source, payload, now=NOW)


def test_recruiter_signal_requires_public_evidence(db_engine) -> None:
    with Session(db_engine) as session:
        source = make_source(session, "Source One")
        result = upsert_vacancy(
            session,
            source,
            {
                "external_id": "job-7",
                "title": "Python Developer",
                "job_url": "https://example.com/jobs/7",
                "recruiter_name": "Public Recruiter",
                "recruiter_activity_evidence": "Public recruiting update.",
                "recruiter_activity_source_url": "https://example.com/recruiting-update",
                "recruiter_activity_checked_at": NOW.isoformat(),
            },
            now=NOW,
        )

        assert result.posting.recruiter_signal_status == "recent_public_signal"


def test_match_result_is_upserted_for_profile_and_vacancy(db_engine) -> None:
    with Session(db_engine) as session:
        profile = Profile(
            github_url="https://github.com/example",
            career_goal="Backend",
            desired_level="junior",
            work_mode="remote",
            locations="Remote",
            priorities="Learning",
            resume_original_name="resume.pdf",
            resume_stored_name="private.pdf",
        )
        source = make_source(session, "Source One")
        session.add(profile)
        session.flush()
        posting = upsert_vacancy(
            session,
            source,
            {
                "external_id": "job-8",
                "title": "Python Developer",
                "job_url": "https://example.com/jobs/8",
            },
            now=NOW,
        ).posting
        session.flush()

        first = upsert_match_result(
            session,
            profile_id=profile.id,
            posting_id=posting.id,
            result={
                "score": 80,
                "criterion_scores": {"technologies": {"score": 90, "weight": 35}},
                "requirements_met": ["Python"],
                "requirements_missing": ["Kubernetes"],
                "explanation": "Boa compatibilidade.",
            },
            now=NOW,
        )
        second = upsert_match_result(
            session,
            profile_id=profile.id,
            posting_id=posting.id,
            result={
                "score": 88,
                "criterion_scores": {"technologies": {"score": 100, "weight": 35}},
                "requirements_met": ["Python", "Kubernetes"],
                "requirements_missing": [],
                "explanation": "Compatibilidade muito boa.",
            },
            now=NOW,
        )

        third = upsert_match_result(
            session,
            profile_id=profile.id,
            posting_id=posting.id,
            result={
                "score": 88,
                "criterion_scores": {"technologies": {"score": 100, "weight": 35}},
                "requirements_met": ["Python", "Kubernetes"],
                "requirements_missing": [],
                "explanation": "Compatibilidade muito boa.",
            },
            now=NOW.replace(minute=5),
        )
        session.commit()

        stored = session.scalar(select(JobMatchResult).where(JobMatchResult.id == first.id))
        assert stored is not None
        assert first.id == second.id == third.id
        assert float(stored.score) == 88.0
        snapshots = session.scalars(select(JobMatchSnapshot).order_by(JobMatchSnapshot.id)).all()
        assert len(snapshots) == 2
        assert float(snapshots[0].score) == 80.0
        assert float(snapshots[1].score) == 88.0
        assert stored.requirements_missing == []
