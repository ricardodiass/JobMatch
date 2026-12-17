from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.config import settings
from jobmatch.services.adzuna_adapter import (
    AdzunaAPIError,
    fetch_adzuna_vacancies,
)
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime.now(UTC)
BASE_SOURCE = {
    "name": "Adzuna",
    "access_method": "api",
    "base_url": "https://api.adzuna.com/v1/api",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://developer.adzuna.com/overview",
    "terms_url": "https://developer.adzuna.com/docs/terms_of_service",
    "robots_url": "https://api.adzuna.com/robots.txt",
    "robots_target_url": "https://api.adzuna.com/v1/api/jobs/br/search/1",
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": "https://api.adzuna.com/v1/api/jobs/br/search/1",
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}


def _enable_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "adzuna_app_id", "test-app-id")
    monkeypatch.setattr(settings, "adzuna_app_key", "test-app-key")
    monkeypatch.setattr(settings, "adzuna_country", "br")


def test_adzuna_normalizes_official_api_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_credentials(monkeypatch)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "123",
                        "title": "Junior Python Developer",
                        "description": "<p>Remote role using Python, FastAPI and Linux.</p>",
                        "redirect_url": "http://www.adzuna.com.br/jobs/land/ad/123",
                        "company": {"display_name": "Example Tecnologia"},
                        "location": {
                            "display_name": "Brasília, DF",
                            "area": ["Brasil", "Distrito Federal", "Brasília"],
                        },
                        "created": "2026-12-17T10:00:00Z",
                        "salary_min": 4000,
                        "salary_max": 6000,
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_adzuna_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "type": "full-time"},
            max_pages=1,
            client=client,
        )

    assert len(requests) == 1
    assert requests[0].url.path == "/v1/api/jobs/br/search/1"
    assert requests[0].url.params["app_id"] == "test-app-id"
    assert requests[0].url.params["app_key"] == "test-app-key"
    assert requests[0].url.params["what"] == "python"
    assert requests[0].url.params["full_time"] == "1"
    assert len(vacancies) == 1
    vacancy = vacancies[0]
    assert vacancy["external_id"] == "123"
    assert vacancy["company_name"] == "Example Tecnologia"
    assert vacancy["job_url"] == "https://www.adzuna.com.br/jobs/land/ad/123"
    assert vacancy["location_label"] == "Brasília, DF"
    assert vacancy["work_mode"] == "remoto"
    assert vacancy["level"] == "junior"
    assert vacancy["salary_currency"] == "BRL"
    assert vacancy["availability_status"] == "unknown"


def test_adzuna_blocks_before_request_without_fresh_approval() -> None:
    source = {**BASE_SOURCE, "enabled": False}
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"results": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_adzuna_vacancies(source, filters={"tag": "python"}, client=client)

    assert called is False


def test_adzuna_requires_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "adzuna_app_id", "")
    monkeypatch.setattr(settings, "adzuna_app_key", "")
    with httpx.Client() as client:
        with pytest.raises(AdzunaAPIError, match="ADZUNA_APP_ID"):
            fetch_adzuna_vacancies(
                BASE_SOURCE, filters={"tag": "python"}, client=client
            )


def test_adzuna_rejects_non_adzuna_redirect_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_credentials(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "bad",
                        "title": "Python Developer",
                        "redirect_url": "https://fakeadzuna.com/jobs/1",
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(AdzunaAPIError, match="link oficial válido"):
            fetch_adzuna_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                max_pages=1,
                client=client,
            )
