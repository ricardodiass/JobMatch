from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import JobPosting, JobSource, Profile
from jobmatch.services.profile_matcher import (
    load_approved_profile,
    recalculate_profile_matches,
)


def valid_profile() -> dict:
    return {
        "schema_version": 1,
        "profile_status": "approved",
        "personal": {},
        "preferences": {
            "career_goal": "Infrastructure",
            "desired_level": "junior",
            "work_mode": "remote",
            "locations": ["Remote Brazil"],
        },
        "skills": [
            {"name": "Python", "classification": "comprovada"},
            {"name": "Docker", "classification": "declarada"},
        ],
        "education": ["Information Technology"],
        "experience": ["Monitoring Linux infrastructure"],
        "github": {"repositories": []},
    }


def seed_profile_and_job(session: Session) -> tuple[Profile, JobPosting]:
    profile = Profile(
        github_url="https://github.com/example",
        career_goal="Infrastructure",
        desired_level="junior",
        work_mode="remote",
        locations="Remote Brazil",
        priorities="Learning",
        resume_original_name="resume.pdf",
        resume_stored_name="private.pdf",
        review_status="approved",
    )
    source = JobSource(
        name="Test source",
        access_method="api",
        base_url="https://api.example.com",
        documentation_url="https://docs.example.com",
        terms_url="https://example.com/terms",
        robots_url="https://api.example.com/robots.txt",
        compliance_status="pending_review",
        enabled=False,
    )
    session.add_all([profile, source])
    session.flush()

    posting = JobPosting(
        source_id=source.id,
        external_id="test-1",
        duplicate_fingerprint="a" * 64,
        title="Junior Python Developer",
        company_name="Example",
        job_url="https://example.com/jobs/1",
        technologies=["Python", "Docker", "Kubernetes"],
        activities=["monitoring", "infrastructure"],
        level="junior",
        work_mode="remote",
        locations=["Remote Brazil"],
        education_requirements=["Information Technology"],
    )
    session.add(posting)
    session.flush()
    return profile, posting


def test_load_approved_profile_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="não encontrado"):
        load_approved_profile(tmp_path / "profile.yaml")


def test_load_approved_profile_rejects_draft(tmp_path: Path) -> None:
    path = tmp_path / "profile.yaml"
    draft = valid_profile()
    draft["profile_status"] = "awaiting_review"
    path.write_text(yaml.safe_dump(draft), encoding="utf-8")

    with pytest.raises(ValueError, match="ainda não foi aprovado"):
        load_approved_profile(path)


def test_recalculate_matches_persists_results_without_network(
    tmp_path: Path,
) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text(
        yaml.safe_dump(valid_profile(), allow_unicode=True),
        encoding="utf-8",
    )

    with Session(engine) as session:
        profile, posting = seed_profile_and_job(session)
        count = recalculate_profile_matches(session, profile_path=profile_path)
        session.commit()

        from jobmatch.models import JobMatchResult

        stored = session.query(JobMatchResult).filter_by(
            profile_id=profile.id,
            job_posting_id=posting.id,
        ).one()

        assert count == 1
        assert 0 <= float(stored.score) <= 100
        assert "kubernetes" in stored.requirements_missing


def test_recalculate_refuses_unapproved_database_profile(
    tmp_path: Path,
) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text(
        yaml.safe_dump(valid_profile()),
        encoding="utf-8",
    )

    with Session(engine) as session:
        profile, _posting = seed_profile_and_job(session)
        profile.review_status = "awaiting_review"

        with pytest.raises(ValueError, match="aprove seu perfil"):
            recalculate_profile_matches(session, profile_path=profile_path)
