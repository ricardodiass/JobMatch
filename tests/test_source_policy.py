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
