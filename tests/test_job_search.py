from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base
from jobmatch.models import JobMatchResult, JobPosting, JobSource, Profile, SearchRun
from jobmatch.services.job_search import SOURCE_FETCHERS, run_manual_search
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


@pytest.fixture
def search_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def make_approved_profile(session: Session) -> Profile:
    profile = Profile(
        github_url="https://github.com/example",
        career_goal="Desenvolvimento Python e infraestrutura",
        desired_level="junior",
        work_mode="remoto",
        locations="Brasil",
        priorities="Python Linux Docker",
        resume_original_name="resume.pdf",
        resume_stored_name="resume.pdf",
        review_status="approved",
    )
    session.add(profile)
    session.flush()
    return profile


def make_approved_source(session: Session, *, enabled: bool = True) -> JobSource:
    source = JobSource(
        name="Jobicy",
        access_method="api",
        base_url="https://jobicy.com/api/jobs",
        documentation_url="https://jobicy.com/jobs-rss-feed",
        terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
        robots_url="https://jobicy.com/robots.txt",
        robots_target_url="https://jobicy.com/api/jobs",
        risk_level="medium",
        compliance_status="approved",
        enabled=enabled,
        last_compliance_check_at=NOW,
        robots_check_status="allowed",
        robots_checked_at=NOW,
        robots_checked_path="https://jobicy.com/api/jobs",
        terms_reviewed_at=NOW,
        attribution_text="Jobicy",
    )
    session.add(source)
    session.flush()
    return source


def write_profile(path: Path) -> None:
    profile_data = {
        "schema_version": 1,
        "profile_status": "approved",
        "personal": {},
        "preferences": {
            "career_goal": "Python",
            "desired_level": "junior",
            "work_mode": "remoto",
            "locations": ["Brasil"],
        },
        "skills": [
            {"name": "Python", "classification": "declarada"},
            {"name": "Linux", "classification": "declarada"},
        ],
        "education": [],
        "experience": [],
    }
    path.write_text(yaml.safe_dump(profile_data), encoding="utf-8")


def sample_vacancy() -> dict:
    return {
        "external_id": "jobicy-100",
        "title": "Python Developer",
        "company_name": "Example",
        "job_url": "https://jobicy.com/jobs/python-developer",
        "description": "Develop APIs with Python and FastAPI.",
        "location_label": "Anywhere",
        "locations": [],
        "work_mode": "remote",
        "level": "Junior",
        "technologies": ["Python", "FastAPI"],
        "activities": ["Engineering"],
        "published_at": "2026-12-15T10:00:00+00:00",
        "salary_min": 3000,
        "salary_max": 5000,
        "salary_currency": "USD",
        "availability_status": "unknown",
        "raw_payload": {},
    }


def test_manual_search_persists_vacancies_and_matches(
    search_session: Session,
    tmp_path: Path,
) -> None:
    profile = make_approved_profile(search_session)
    make_approved_source(search_session)
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)
    captured = {}

    def fake_fetcher(source, *, filters, max_pages):
        captured["source"] = source
        captured["filters"] = filters
        captured["max_pages"] = max_pages
        return [sample_vacancy()]

    run = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python", "order": "match"},
        now=NOW,
        fetcher=fake_fetcher,
    )

    assert run.status == "completed"
    assert run.records_received == 1
    assert run.postings_created == 1
    assert run.postings_updated == 0
    assert run.collection_complete is True
    assert len(run.posting_ids) == 1
    assert run.not_seen_posting_ids == []
    assert captured["filters"]["tag"] == "python"
    assert captured["source"]["base_url"] == "https://jobicy.com/api/jobs"
    posting = search_session.scalar(select(JobPosting))
    match = search_session.scalar(select(JobMatchResult))
    assert posting is not None
    assert posting.availability_status == "unknown"
    assert match is not None
    assert match.profile_id == profile.id
    assert float(match.score) > 0


def test_completed_same_query_records_exact_membership_and_missing_vacancies(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    make_approved_source(search_session)
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)

    first = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python", "order": "match"},
        now=NOW,
        fetcher=lambda *_args, **_kwargs: [sample_vacancy()],
    )
    assert first.collection_complete is True
    assert len(first.posting_ids) == 1

    second = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python", "order": "match"},
        now=NOW.replace(minute=10),
        fetcher=lambda *_args, **_kwargs: [],
    )

    assert second.collection_complete is True
    assert second.posting_ids == []
    assert second.not_seen_posting_ids == first.posting_ids


def test_partial_collection_does_not_mark_vacancies_as_missing(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    make_approved_source(search_session)
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)

    first = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python", "order": "match"},
        now=NOW,
        fetcher=lambda *_args, **_kwargs: [sample_vacancy()],
    )

    class PartialResults(list):
        is_partial = True

    second = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python", "order": "match"},
        now=NOW.replace(minute=10),
        fetcher=lambda *_args, **_kwargs: PartialResults(),
    )

    assert first.posting_ids
    assert second.collection_complete is False
    assert second.not_seen_posting_ids == []


def test_manual_search_blocks_when_source_is_disabled(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    make_approved_source(search_session, enabled=False)
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)

    def unexpected_fetcher(*args, **kwargs):
        pytest.fail("A fonte desativada não deve provocar chamada externa.")

    with pytest.raises(CollectionBlockedError, match="ainda não foi aprovada"):
        run_manual_search(
            search_session,
            profile_path=profile_path,
            filters={"tag": "python", "order": "match"},
            now=NOW,
            fetcher=unexpected_fetcher,
        )

    assert search_session.scalar(select(SearchRun)) is None


def test_failed_fetch_is_recorded_without_partial_vacancies(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    make_approved_source(search_session)
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)

    def failing_fetcher(*args, **kwargs):
        raise RuntimeError("API temporariamente indisponível.")

    with pytest.raises(RuntimeError, match="indisponível"):
        run_manual_search(
            search_session,
            profile_path=profile_path,
            filters={"tag": "python", "order": "match"},
            now=NOW,
            fetcher=failing_fetcher,
        )

    run = search_session.scalar(select(SearchRun))
    assert run is not None
    assert run.status == "failed"
    assert "indisponível" in (run.error_message or "")
    assert search_session.scalar(select(JobPosting)) is None


def test_manual_search_requires_approved_profile(
    search_session: Session,
    tmp_path: Path,
) -> None:
    profile = make_approved_profile(search_session)
    profile.review_status = "awaiting_review"
    make_approved_source(search_session)
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)

    with pytest.raises(ValueError, match="aprove seu perfil"):
        run_manual_search(
            search_session,
            profile_path=profile_path,
            filters={"tag": "python", "order": "match"},
            now=NOW,
            fetcher=lambda *args, **kwargs: [],
        )


def test_manual_search_selects_remote_ok_and_limits_to_one_page(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    source = JobSource(
        name="Remote OK",
        access_method="api",
        base_url="https://remoteok.com",
        documentation_url="https://remoteok.com/faq",
        terms_url="https://remoteok.com/legal",
        robots_url="https://remoteok.com/robots.txt",
        robots_target_url="https://remoteok.com/api",
        risk_level="medium",
        compliance_status="approved",
        enabled=True,
        last_compliance_check_at=NOW,
        robots_check_status="allowed",
        robots_checked_at=NOW,
        robots_checked_path="https://remoteok.com/api",
        terms_reviewed_at=NOW,
        attribution_text="Remote OK",
    )
    search_session.add(source)
    search_session.flush()
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)
    captured = {}

    def fake_fetcher(source_data, *, filters, max_pages):
        captured["source"] = source_data
        captured["filters"] = filters
        captured["max_pages"] = max_pages
        vacancy = sample_vacancy()
        vacancy["external_id"] = "remoteok-100"
        vacancy["job_url"] = "https://remoteok.com/remote-jobs/100-python"
        vacancy["application_url"] = "https://jobs.example.com/100"
        return [vacancy]

    run = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python"},
        source_name="Remote OK",
        max_pages=3,
        now=NOW,
        fetcher=fake_fetcher,
    )

    assert run.status == "completed"
    assert run.source_id == source.id
    assert run.query_parameters["max_pages"] == 1
    assert captured["source"]["name"] == "Remote OK"
    assert captured["max_pages"] == 1
    assert search_session.scalar(select(JobPosting)).source_id == source.id

def test_manual_search_selects_weworkremotely_and_limits_to_one_request(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    endpoint = (
        "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss"
    )
    source = JobSource(
        name="We Work Remotely",
        access_method="rss",
        base_url="https://weworkremotely.com",
        documentation_url="https://weworkremotely.com/remote-job-rss-feed",
        terms_url="https://weworkremotely.com/terms-and-conditions",
        robots_url="https://weworkremotely.com/robots.txt",
        robots_target_url=endpoint,
        risk_level="medium",
        compliance_status="approved",
        enabled=True,
        last_compliance_check_at=NOW,
        robots_check_status="allowed",
        robots_checked_at=NOW,
        robots_checked_path=endpoint,
        terms_reviewed_at=NOW,
        attribution_text="We Work Remotely",
    )
    search_session.add(source)
    search_session.flush()
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)
    captured = {}

    def fake_fetcher(source_data, *, filters, max_pages):
        captured["source"] = source_data
        captured["filters"] = filters
        captured["max_pages"] = max_pages
        vacancy = sample_vacancy()
        vacancy["external_id"] = "wwr-100"
        vacancy["job_url"] = (
            "https://weworkremotely.com/remote-jobs/example-python-devops"
        )
        vacancy["application_url"] = vacancy["job_url"]
        return [vacancy]

    run = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python"},
        source_name="We Work Remotely",
        max_pages=3,
        now=NOW,
        fetcher=fake_fetcher,
    )

    assert run.status == "completed"
    assert run.source_id == source.id
    assert run.query_parameters["max_pages"] == 1
    assert captured["source"]["name"] == "We Work Remotely"
    assert captured["filters"] == {"tag": "python"}
    assert captured["max_pages"] == 1
    assert search_session.scalar(select(JobPosting)).source_id == source.id


def test_manual_search_selects_empregando_brasil_and_limits_to_one_request(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    endpoint = "https://empregandobrasil.com.br/feeds/partners/jobs.xml"
    source = JobSource(
        name="Empregando Brasil",
        access_method="xml",
        base_url="https://empregandobrasil.com.br",
        documentation_url="https://empregandobrasil.com.br/parceiros/",
        terms_url="https://empregandobrasil.com.br/termos/",
        robots_url="https://empregandobrasil.com.br/robots.txt",
        robots_target_url=endpoint,
        risk_level="medium",
        compliance_status="approved",
        enabled=True,
        last_compliance_check_at=NOW,
        robots_check_status="allowed",
        robots_checked_at=NOW,
        robots_checked_path=endpoint,
        terms_reviewed_at=NOW,
        attribution_text="Empregando Brasil",
    )
    search_session.add(source)
    search_session.flush()
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)
    captured = {}

    def fake_fetcher(source_data, *, filters, max_pages):
        captured["source"] = source_data
        captured["filters"] = filters
        captured["max_pages"] = max_pages
        vacancy = sample_vacancy()
        vacancy["external_id"] = "empregando-br-100"
        vacancy["job_url"] = "https://empregandobrasil.com.br/vagas/100"
        return [vacancy]

    run = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters={"tag": "python", "level": "junior"},
        source_name="Empregando Brasil",
        max_pages=3,
        now=NOW,
        fetcher=fake_fetcher,
    )

    assert run.status == "completed"
    assert run.source_id == source.id
    assert run.query_parameters["max_pages"] == 1
    assert captured["source"]["name"] == "Empregando Brasil"
    assert captured["filters"] == {"tag": "python", "level": "junior"}
    assert captured["max_pages"] == 1
    assert search_session.scalar(select(JobPosting)).source_id == source.id


def test_manual_search_applies_locality_filters_after_adapter_fetch(
    search_session: Session,
    tmp_path: Path,
) -> None:
    make_approved_profile(search_session)
    make_approved_source(search_session)
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)
    captured = {}

    brazil_remote = sample_vacancy()
    brazil_remote.update(
        external_id="jobicy-brazil-remote",
        title="Python Developer — Brazil",
        job_url="https://jobicy.com/jobs/python-brazil",
        location_label="Brazil",
        locations=["Brazil"],
        work_mode="remote",
        raw_payload={"country": "BR"},
    )
    worldwide_remote = sample_vacancy()
    worldwide_remote.update(
        external_id="jobicy-worldwide-remote",
        title="Linux Engineer — Worldwide",
        job_url="https://jobicy.com/jobs/linux-worldwide",
        location_label="Anywhere in the World",
        locations=[],
        work_mode="remote",
        raw_payload={},
    )
    usa_remote = sample_vacancy()
    usa_remote.update(
        external_id="jobicy-usa-only",
        title="Senior Python Engineer — USA Only",
        job_url="https://jobicy.com/jobs/python-usa-only",
        location_label="USA Only",
        locations=["USA"],
        work_mode="remote",
        raw_payload={"country": "US"},
    )

    def fake_fetcher(source, *, filters, max_pages):
        captured["filters"] = filters
        captured["max_pages"] = max_pages
        return [brazil_remote, worldwide_remote, usa_remote]

    requested_filters = {
        "tag": "python",
        "order": "match",
        "location": "Brasília - DF",
        "work_mode": "remoto",
    }
    run = run_manual_search(
        search_session,
        profile_path=profile_path,
        filters=requested_filters,
        source_name="Jobicy",
        now=NOW,
        fetcher=fake_fetcher,
    )

    assert run.status == "completed"
    assert run.records_received == 2
    assert run.postings_created == 2
    assert captured["filters"] == {"tag": "python", "order": "match"}
    assert captured["max_pages"] == 3
    assert run.query_parameters["location"] == "Brasília - DF"
    assert run.query_parameters["work_mode"] == "remoto"
    stored_postings = search_session.scalars(select(JobPosting)).all()
    assert {posting.external_id for posting in stored_postings} == {
        "jobicy-brazil-remote",
        "jobicy-worldwide-remote",
    }


def test_new_public_api_sources_are_registered_for_manual_search() -> None:
    assert {"Huork", "Himalayas", "Arbeitnow"} <= set(SOURCE_FETCHERS)


def test_scheduled_search_rejects_manual_only_source(
    search_session: Session, tmp_path: Path
) -> None:
    make_approved_profile(search_session)
    source = make_approved_source(search_session)
    source.name = "Remote OK"
    search_session.commit()
    profile_path = tmp_path / "profile.yaml"
    write_profile(profile_path)

    def unexpected_fetcher(*_args, **_kwargs):
        pytest.fail("Uma fonte manual não deve ser consultada automaticamente.")

    with pytest.raises(CollectionBlockedError, match="agendamento automático"):
        run_manual_search(
            search_session,
            profile_path=profile_path,
            filters={"tag": "python"},
            source_name="Remote OK",
            triggered_by="scheduled",
            now=NOW,
            fetcher=unexpected_fetcher,
        )
    assert search_session.scalars(select(SearchRun)).all() == []
