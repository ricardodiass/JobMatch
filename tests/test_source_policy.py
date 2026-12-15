import pytest

from jobmatch.services.source_policy import (
    CollectionBlockedError,
    ensure_source_collection_allowed,
)


def test_source_is_blocked_by_default() -> None:
    source = {
        "name": "Candidate source",
        "access_method": "api",
        "enabled": False,
        "compliance_status": "pending_review",
    }

    with pytest.raises(CollectionBlockedError, match="coleta desativada"):
        ensure_source_collection_allowed(source)


def test_source_requires_compliance_approval() -> None:
    source = {
        "name": "Candidate source",
        "access_method": "api",
        "enabled": True,
        "compliance_status": "pending_review",
        "last_compliance_check_at": "2026-12-15T00:00:00Z",
    }

    with pytest.raises(CollectionBlockedError, match="ainda não foram aprovados"):
        ensure_source_collection_allowed(source)


def test_source_requires_recorded_review_date() -> None:
    source = {
        "name": "Candidate source",
        "access_method": "api",
        "enabled": True,
        "compliance_status": "approved",
    }

    with pytest.raises(CollectionBlockedError, match="data da última verificação"):
        ensure_source_collection_allowed(source)


def test_fully_approved_source_passes_gate() -> None:
    source = {
        "name": "Approved source",
        "access_method": "api",
        "enabled": True,
        "compliance_status": "approved",
        "last_compliance_check_at": "2026-12-15T00:00:00Z",
    }

    ensure_source_collection_allowed(source)


def test_unknown_access_method_is_rejected() -> None:
    source = {
        "name": "Unsupported source",
        "access_method": "browser_extension",
        "enabled": True,
        "compliance_status": "approved",
        "last_compliance_check_at": "2026-12-15T00:00:00Z",
    }

    with pytest.raises(CollectionBlockedError, match="método de acesso"):
        ensure_source_collection_allowed(source)
