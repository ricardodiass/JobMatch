from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.config import settings
from jobmatch.services.greenhouse_adapter import (
    GreenhouseAPIError,
    fetch_greenhouse_vacancies,
)
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime.now(UTC)
BASE_SOURCE = {
    "name": "Greenhouse Job Board API",
    "access_method": "api",
    "base_url": "https://boards-api.greenhouse.io/v1",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://docs.greenhouse.io/job-board",
    "terms_url": "https://www.greenhouse.com/terms-of-service",
    "robots_url": "https://boards-api.greenhouse.io/robots.txt",
    "robots_target_url": (
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
    ),
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": (
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
    ),
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}


def test_greenhouse_fetches_and_normalizes_public_board_jobs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "greenhouse_board_tokens", "acme:Acme Tecnologia")
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": 123,
                        "title": "Junior Python Developer",
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
                        "updated_at": "2026-12-17T10:00:00-03:00",
                        "content": (
                            "<p>Remote engineering role using Python and FastAPI.</p>"
                        ),
                        "location": {"name": "Remote - Brazil"},
                        "departments": [{"name": "Engineering"}],
                        "offices": [{"name": "Brazil"}],
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_greenhouse_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "level": "junior"},
            max_pages=1,
            client=client,
            sleeper=lambda _: None,
        )

    assert len(requests) == 1
    assert requests[0].url.path == "/v1/boards/acme/jobs"
    assert requests[0].url.params["content"] == "true"
    assert len(vacancies) == 1
    vacancy = vacancies[0]
    assert vacancy["external_id"] == "acme:123"
    assert vacancy["company_name"] == "Acme Tecnologia"
    assert vacancy["title"] == "Junior Python Developer"
    assert vacancy["work_mode"] == "remoto"
    assert vacancy["level"] == "junior"
    assert vacancy["technologies"] == ["FastAPI", "Python"]
    assert vacancy["activities"] == ["Engineering"]
    assert vacancy["published_at"] is None
    assert vacancy["availability_status"] == "unknown"


def test_greenhouse_requires_board_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "greenhouse_board_tokens", "")
    with httpx.Client() as client:
        with pytest.raises(GreenhouseAPIError, match="GREENHOUSE_BOARD_TOKENS"):
            fetch_greenhouse_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_greenhouse_blocks_before_request_without_source_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "greenhouse_board_tokens", "acme:Acme Tecnologia")
    source = {**BASE_SOURCE, "enabled": False}
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"jobs": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_greenhouse_vacancies(
                source,
                filters={"tag": "python"},
                client=client,
            )

    assert called is False


def test_greenhouse_rejects_invalid_board_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "greenhouse_board_tokens", "../private")
    with httpx.Client() as client:
        with pytest.raises(GreenhouseAPIError, match="token de um quadro público"):
            fetch_greenhouse_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )
