from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.jobicy_status_adapter import (
    JOBICY_STATUS_URL,
    JobicyStatusAPIError,
    JobicyStatusBatch,
    fetch_jobicy_statuses,
)

NOW = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)


def approved_source() -> dict:
    return {
        "name": "Jobicy",
        "access_method": "api",
        "base_url": "https://jobicy.com/api/jobs",
        "enabled": True,
        "compliance_status": "approved",
        "documentation_url": "https://jobicy.com/jobs-rss-feed",
        "terms_url": "https://jobicy.com/jobs-rss-feed#fair-use",
        "robots_url": "https://jobicy.com/robots.txt",
        "robots_target_url": "https://jobicy.com/api/jobs",
        "robots_check_status": "allowed",
        "robots_checked_at": NOW,
        "robots_checked_path": "https://jobicy.com/api/jobs",
        "terms_reviewed_at": NOW,
        "last_compliance_check_at": NOW,
        "status_robots_target_url": JOBICY_STATUS_URL,
        "status_robots_check_status": "allowed",
        "status_robots_checked_at": NOW,
        "status_robots_checked_path": JOBICY_STATUS_URL,
    }


def test_status_adapter_validates_and_normalizes_batch() -> None:
    payload = {
        "success": True,
        "count": 2,
        "checkedAt": "2026-12-16T20:00:00+00:00",
        "jobs": [
            {"id": 101, "status": "active"},
            {"id": 202, "status": "closed"},
        ],
    }
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.url.path == "/api/jobs/status"
        assert request.url.params["ids"] == "101,202"
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch_jobicy_statuses(
            approved_source(),
            ids=["101", 202],
            client=client,
            sleeper=lambda _delay: None,
        )

    assert isinstance(result, JobicyStatusBatch)
    assert result.statuses == {"101": "active", "202": "closed"}
    assert result.checked_at == NOW
    assert len(requests) == 1


def test_status_adapter_waits_for_retry_after() -> None:
    attempts = []
    delays = []
    payload = {
        "success": True,
        "count": 1,
        "checkedAt": NOW.isoformat(),
        "jobs": [{"id": 101, "status": "unknown"}],
    }

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch_jobicy_statuses(
            approved_source(), ids=[101], client=client, sleeper=delays.append
        )

    assert result.statuses == {"101": "unknown"}
    assert delays == [2.0]
    assert len(attempts) == 2


def test_status_adapter_blocks_when_status_robots_is_not_approved() -> None:
    source = approved_source()
    source["status_robots_check_status"] = "blocked"
    called = []

    def handler(_request: httpx.Request) -> httpx.Response:
        called.append(True)
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match="robots.txt não autorizou"):
            fetch_jobicy_statuses(
                source, ids=[101], client=client, sleeper=lambda _delay: None
            )

    assert called == []


@pytest.mark.parametrize("ids", [[], [0], [-1], ["abc"], [True], [1, 1], list(range(1, 102))])
def test_status_adapter_rejects_invalid_id_batches(ids) -> None:
    # The request must be rejected before the HTTP client is needed.
    with pytest.raises(ValueError):
        fetch_jobicy_statuses(
            approved_source(), ids=ids, sleeper=lambda _delay: None
        )


def test_status_adapter_rejects_unknown_status_values() -> None:
    payload = {
        "success": True,
        "count": 1,
        "checkedAt": NOW.isoformat(),
        "jobs": [{"id": 101, "status": "maybe"}],
    }

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(JobicyStatusAPIError, match="estado de disponibilidade"):
            fetch_jobicy_statuses(
                approved_source(), ids=[101], client=client, sleeper=lambda _delay: None
            )
