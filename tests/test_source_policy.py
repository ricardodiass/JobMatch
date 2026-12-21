from datetime import UTC, datetime, timedelta

import pytest

from jobmatch.services.source_policy import (
    CollectionBlockedError,
    ensure_source_collection_allowed,
)

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def approved_source() -> dict:
    return {
        "name": "Candidate source",
        "access_method": "api",
        "enabled": True,
        "compliance_status": "approved",
        "documentation_url": "https://docs.example.com",
        "terms_url": "https://example.com/terms",
        "robots_url": "https://api.example.com/robots.txt",
        "robots_target_url": "https://api.example.com/jobs",
        "robots_check_status": "allowed",
        "robots_checked_at": NOW,
        "robots_checked_path": "https://api.example.com/jobs",
        "terms_reviewed_at": NOW,
        "last_compliance_check_at": NOW,
    }


def test_source_is_blocked_by_default() -> None:
    source = approved_source()
    source["enabled"] = False
    source["compliance_status"] = "pending_review"

    with pytest.raises(CollectionBlockedError, match="coleta desativada"):
        ensure_source_collection_allowed(source, now=NOW)


def test_source_requires_compliance_approval() -> None:
    source = approved_source()
    source["compliance_status"] = "pending_review"

    with pytest.raises(CollectionBlockedError, match="ainda não foram aprovados"):
        ensure_source_collection_allowed(source, now=NOW)


def test_source_requires_recorded_review_date() -> None:
    source = approved_source()
    source["last_compliance_check_at"] = None

    with pytest.raises(CollectionBlockedError, match="data da última verificação"):
        ensure_source_collection_allowed(source, now=NOW)


def test_source_requires_all_compliance_reference_urls() -> None:
    source = approved_source()
    source["robots_url"] = ""

    with pytest.raises(CollectionBlockedError, match="robots_url"):
        ensure_source_collection_allowed(source, now=NOW)


def test_source_review_must_be_recent() -> None:
    source = approved_source()
    source["last_compliance_check_at"] = NOW - timedelta(days=31)

    with pytest.raises(CollectionBlockedError, match="vencida"):
        ensure_source_collection_allowed(source, now=NOW)


def test_fully_approved_source_passes_gate() -> None:
    ensure_source_collection_allowed(approved_source(), now=NOW)


def test_unknown_access_method_is_rejected() -> None:
    source = approved_source()
    source["access_method"] = "browser_extension"

    with pytest.raises(CollectionBlockedError, match="método de acesso"):
        ensure_source_collection_allowed(source, now=NOW)



def test_source_requires_an_exact_robots_target() -> None:
    source = approved_source()
    source["robots_checked_path"] = "https://api.example.com/other"

    with pytest.raises(CollectionBlockedError, match="difere do endpoint"):
        ensure_source_collection_allowed(source, now=NOW)


def test_source_requires_allowed_robots_result() -> None:
    source = approved_source()
    source["robots_check_status"] = "blocked"

    with pytest.raises(CollectionBlockedError, match="robots.txt não autorizou"):
        ensure_source_collection_allowed(source, now=NOW)


def test_source_requires_recent_robots_check() -> None:
    source = approved_source()
    source["robots_checked_at"] = NOW - timedelta(days=31)

    with pytest.raises(CollectionBlockedError, match="verificação do robots.txt"):
        ensure_source_collection_allowed(source, now=NOW)


def test_source_requires_recent_terms_review() -> None:
    source = approved_source()
    source["terms_reviewed_at"] = None

    with pytest.raises(CollectionBlockedError, match="Termos de Uso"):
        ensure_source_collection_allowed(source, now=NOW)



def test_manual_only_source_is_rejected_for_scheduled_collection() -> None:
    source = approved_source()
    source["name"] = "Remote OK"

    with pytest.raises(CollectionBlockedError, match="apenas buscas manuais"):
        ensure_source_collection_allowed(
            source,
            now=NOW,
            collection_scope="scheduled",
        )


@pytest.mark.parametrize("source_name", ["Huork", "Himalayas", "Arbeitnow"])
def test_new_sources_are_manual_only(source_name: str) -> None:
    source = approved_source()
    source["name"] = source_name

    with pytest.raises(CollectionBlockedError, match="apenas buscas manuais"):
        ensure_source_collection_allowed(
            source,
            now=NOW,
            collection_scope="scheduled",
        )


def test_jobicy_is_allowed_for_scheduled_collection() -> None:
    source = approved_source()
    source["name"] = "Jobicy"

    ensure_source_collection_allowed(
        source,
        now=NOW,
        collection_scope="scheduled",
    )
