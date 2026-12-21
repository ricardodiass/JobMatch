from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import JobApplication, JobPosting, JobSource, Profile
from jobmatch.services.application_tracker import (
    APPLICATION_STATUSES,
    delete_application,
    save_application,
    update_application,
)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
def application_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _profile(session: Session) -> Profile:
    profile = Profile(
        github_url="https://github.com/example",
        career_goal="DevOps",
        desired_level="junior",
        work_mode="indiferente",
        locations="Brasília - DF",
        priorities="Linux",
        resume_original_name="cv.pdf",
        resume_stored_name="cv.pdf",
        review_status="approved",
    )
    session.add(profile)
    session.flush()
    return profile


def _posting(
    session: Session,
    *,
    duplicate_of_id: int | None = None,
    source_name: str = "Source",
) -> JobPosting:
    source = JobSource(
        name=source_name,
        access_method="api",
        base_url="https://example.com",
        documentation_url="https://example.com/docs",
        terms_url="https://example.com/terms",
        robots_url="https://example.com/robots.txt",
        robots_target_url="https://example.com/api/jobs",
        compliance_status="pending_robots_review",
        enabled=False,
    )
    session.add(source)
    session.flush()
    posting = JobPosting(
        source_id=source.id,
        external_id=f"opening-{source.id}",
        duplicate_fingerprint=f"{source.id:064d}",
        duplicate_of_id=duplicate_of_id,
        title="Analista de Infraestrutura Júnior",
        company_name="Empresa Exemplo",
        description="Vaga de infraestrutura.",
        job_url=f"https://example.com/jobs/{source.id}",
        locations=["Brasília - DF"],
        technologies=["Linux"],
    )
    session.add(posting)
    session.flush()
    return posting


def test_save_application_is_idempotent_and_does_not_downgrade_status(
    application_session: Session,
) -> None:
    profile = _profile(application_session)
    posting = _posting(application_session)
    application, created = save_application(
        application_session,
        profile_id=profile.id,
        posting_id=posting.id,
        now=NOW,
    )
    assert created is True
    assert application.status == "interested"
    assert application.priority == "normal"

    update_application(
        application_session,
        application_id=application.id,
        profile_id=profile.id,
        status="interview",
        notes="Entrevista técnica agendada.",
        priority="high",
        now=NOW,
    )
    saved_again, second_created = save_application(
        application_session,
        profile_id=profile.id,
        posting_id=posting.id,
        now=NOW,
    )

    assert second_created is False
    assert saved_again.id == application.id
    assert saved_again.status == "interview"
    assert saved_again.notes == "Entrevista técnica agendada."
    assert saved_again.priority == "high"
    assert saved_again.applied_at == NOW


def test_save_duplicate_listing_links_to_canonical_application(
    application_session: Session,
) -> None:
    profile = _profile(application_session)
    canonical = _posting(application_session)
    duplicate = _posting(
        application_session,
        duplicate_of_id=canonical.id,
        source_name="Other Source",
    )

    application, created = save_application(
        application_session,
        profile_id=profile.id,
        posting_id=duplicate.id,
        now=NOW,
    )

    assert created is True
    assert application.job_posting_id == canonical.id


def test_update_application_validates_status_and_notes(
    application_session: Session,
) -> None:
    profile = _profile(application_session)
    posting = _posting(application_session)
    application, _ = save_application(
        application_session,
        profile_id=profile.id,
        posting_id=posting.id,
        now=NOW,
    )

    with pytest.raises(ValueError, match="status válido"):
        update_application(
            application_session,
            application_id=application.id,
            profile_id=profile.id,
            status="unknown",
            notes="",
            now=NOW,
        )

    with pytest.raises(ValueError, match="5000 caracteres"):
        update_application(
            application_session,
            application_id=application.id,
            profile_id=profile.id,
            status="interested",
            notes="x" * 5001,
            now=NOW,
        )


def test_application_notes_cannot_be_changed_by_another_profile(
    application_session: Session,
) -> None:
    owner = _profile(application_session)
    other = _profile(application_session)
    posting = _posting(application_session)
    application, _ = save_application(
        application_session,
        profile_id=owner.id,
        posting_id=posting.id,
        now=NOW,
    )

    with pytest.raises(ValueError, match="não foi encontrada"):
        update_application(
            application_session,
            application_id=application.id,
            profile_id=other.id,
            status="applied",
            notes="Tentativa indevida",
            now=NOW,
        )


def test_application_status_catalog_has_all_pipeline_stages() -> None:
    assert set(APPLICATION_STATUSES) == {
        "interested",
        "preparing",
        "applied",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
    }


def test_application_priority_is_validated_and_updated(application_session: Session) -> None:
    profile = _profile(application_session)
    posting = _posting(application_session)
    application, _ = save_application(
        application_session,
        profile_id=profile.id,
        posting_id=posting.id,
        now=NOW,
    )

    with pytest.raises(ValueError, match="prioridade válida"):
        update_application(
            application_session,
            application_id=application.id,
            profile_id=profile.id,
            status="interested",
            notes="",
            priority="urgent",
            now=NOW,
        )

    updated = update_application(
        application_session,
        application_id=application.id,
        profile_id=profile.id,
        status="interested",
        notes="",
        priority="high",
        now=NOW,
    )
    assert updated.priority == "high"

def test_delete_application_only_removes_own_follow_up(application_session: Session) -> None:
    owner = _profile(application_session)
    other = _profile(application_session)
    posting = _posting(application_session)
    application, _ = save_application(
        application_session, profile_id=owner.id, posting_id=posting.id, now=NOW
    )
    application_id = application.id
    with pytest.raises(ValueError, match="não foi encontrada"):
        delete_application(application_session, application_id=application_id, profile_id=other.id)
    delete_application(application_session, application_id=application_id, profile_id=owner.id)
    assert application_session.get(JobApplication, application_id) is None
    assert application_session.get(JobPosting, posting.id) is not None
    with pytest.raises(ValueError, match="não foi encontrada"):
        delete_application(application_session, application_id=application_id, profile_id=owner.id)
