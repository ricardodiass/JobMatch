from datetime import UTC, datetime, timedelta

from jobmatch.services.vacancy_identity import (
    are_likely_duplicates,
    build_duplicate_fingerprint,
    classify_recruiter_signal,
    normalize_job_url,
    normalize_text,
)


def test_url_normalization_removes_tracking_but_keeps_job_id() -> None:
    normalized = normalize_job_url(
        "https://EXAMPLE.com/careers/job/?gh_jid=123&utm_source=newsletter&ref=feed"
    )

    assert normalized == "https://example.com/careers/job?gh_jid=123"


def test_duplicate_fingerprint_matches_tracking_variants() -> None:
    first = build_duplicate_fingerprint(
        title="Desenvolvedor Python Júnior",
        company_name="Empresa Exemplo",
        job_url="https://jobs.example.com/role/123?utm_source=feed",
    )
    second = build_duplicate_fingerprint(
        title="Developer",
        company_name="Different display company",
        application_url="https://jobs.example.com/role/123?ref=homepage",
    )

    assert first == second


def test_fallback_fingerprint_normalizes_accents_and_punctuation() -> None:
    first = build_duplicate_fingerprint(
        title="Analista de Infraestrutura - Júnior",
        company_name="Empresa São Paulo S.A.",
        location="Brasília - DF",
    )
    second = build_duplicate_fingerprint(
        title="Analista de Infraestrutura Júnior",
        company_name="Empresa Sao Paulo S A",
        location="Brasilia DF",
    )

    assert first == second
    assert normalize_text("São Paulo!") == "sao paulo"


def test_recruiter_activity_is_not_inferred_from_name_only() -> None:
    status = classify_recruiter_signal(
        recruiter_name="Recruiter Example",
        activity_evidence=None,
        activity_source_url=None,
        activity_checked_at=None,
    )

    assert status == "identified"


def test_recent_recruiter_signal_requires_source_and_evidence() -> None:
    checked_at = datetime(2026, 12, 14, tzinfo=UTC)
    status = classify_recruiter_signal(
        recruiter_name="Recruiter Example",
        activity_evidence="A page publicly showed a recent recruiting update.",
        activity_source_url="https://example.com/public-update",
        activity_checked_at=checked_at,
        now=datetime(2026, 12, 15, tzinfo=UTC),
    )

    assert status == "recent_public_signal"


def test_old_recruiter_signal_is_not_recent() -> None:
    checked_at = datetime.now(UTC) - timedelta(days=60)
    status = classify_recruiter_signal(
        recruiter_name="Recruiter Example",
        activity_evidence="Old public reference.",
        activity_source_url="https://example.com/old-update",
        activity_checked_at=checked_at,
    )

    assert status == "identified"


def test_likely_duplicate_matches_different_urls_and_seniority_suffix() -> None:
    first = {
        "title": "Analista de Infraestrutura Júnior",
        "company_name": "Empresa Exemplo S.A.",
        "location_label": "Brasília - DF",
        "published_at": "2026-12-10T09:00:00Z",
    }
    second = {
        "title": "Analista de Infraestrutura",
        "company_name": "Empresa Exemplo",
        "location_label": "Brasilia DF, Brasil",
        "published_at": "2026-12-17T10:00:00Z",
    }

    assert are_likely_duplicates(first, second)


def test_likely_duplicate_rejects_different_company_or_location() -> None:
    first = {
        "title": "Python Backend Developer",
        "company_name": "Empresa A",
        "location_label": "Brasília - DF",
    }
    other_company = {**first, "company_name": "Empresa B"}
    other_location = {**first, "location_label": "São Paulo - SP"}

    assert not are_likely_duplicates(first, other_company)
    assert not are_likely_duplicates(first, other_location)


def test_likely_duplicate_rejects_publications_far_apart() -> None:
    first = {
        "title": "Python Backend Developer",
        "company_name": "Empresa Exemplo",
        "location_label": "Remoto",
        "published_at": "2026-10-01T09:00:00Z",
    }
    second = {
        **first,
        "published_at": "2026-12-17T09:00:00Z",
    }

    assert not are_likely_duplicates(first, second)
