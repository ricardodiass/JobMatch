from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.remoteok_adapter import (
    RemoteOKAPIError,
    fetch_remoteok_vacancies,
)
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime.now(UTC)
BASE_SOURCE = {
    "name": "Remote OK",
    "access_method": "api",
    "base_url": "https://remoteok.com",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://remoteok.com/faq",
    "terms_url": "https://remoteok.com/legal",
    "robots_url": "https://remoteok.com/robots.txt",
    "robots_target_url": "https://remoteok.com/api",
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": "https://remoteok.com/api",
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}


def test_remoteok_fetches_and_normalizes_public_feed() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json=[
                {"legal": "Public job feed metadata"},
                {
                    "id": 123,
                    "slug": "junior-python-developer",
                    "position": "Junior Python Developer",
                    "company": "Example Tecnologia",
                    "location": "Brazil",
                    "description": (
                        "<p>Remote engineering role using Python, FastAPI and Linux.</p>"
                    ),
                    "tags": ["python", "backend"],
                    "date": "2026-12-17T10:00:00Z",
                    "url": "https://remoteok.com/remote-jobs/123-example",
                    "apply_url": "https://jobs.example.com/123",
                    "salary_min": 3000,
                    "salary_max": 5000,
                    "salary_currency": "USD",
                },
            ],
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_remoteok_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            max_pages=1,
            client=client,
        )

    assert len(requests) == 1
    assert requests[0].url.path == "/api"
    assert requests[0].url.params["tag"] == "python"
    assert len(vacancies) == 1
    vacancy = vacancies[0]
    assert vacancy["external_id"] == "123"
    assert vacancy["title"] == "Junior Python Developer"
    assert vacancy["company_name"] == "Example Tecnologia"
    assert vacancy["job_url"] == "https://remoteok.com/remote-jobs/123-example"
    assert vacancy["application_url"] == "https://jobs.example.com/123"
    assert vacancy["work_mode"] == "remoto"
    assert vacancy["level"] == "junior"
    assert vacancy["technologies"] == ["FastAPI", "Linux", "Python"]
    assert vacancy["published_at"] == "2026-12-17T10:00:00Z"
    assert vacancy["availability_status"] == "unknown"


def test_remoteok_blocks_before_request_without_fresh_approval() -> None:
    source = {**BASE_SOURCE, "enabled": False}
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json=[])

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_remoteok_vacancies(
                source,
                filters={"tag": "python"},
                client=client,
            )

    assert called is False


def test_remoteok_rejects_non_official_job_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json=[
                {
                    "id": 123,
                    "position": "Python Developer",
                    "url": "https://fake-remoteok.example/jobs/123",
                }
            ],
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RemoteOKAPIError, match="link HTTPS oficial"):
            fetch_remoteok_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_remoteok_rejects_unknown_filters() -> None:
    with pytest.raises(ValueError, match="Filtros Remote OK"):
        fetch_remoteok_vacancies(
            BASE_SOURCE,
            filters={"unknown": "value", "tag": "python"},
        )


def test_remoteok_search_supports_or_alternatives() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "tag" not in request.url.params
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json=[
                {
                    "id": 401,
                    "position": "Python Backend Developer",
                    "company": "Python Co",
                    "location": "Brazil",
                    "description": "Build Python APIs.",
                    "tags": ["python"],
                    "url": "https://remoteok.com/remote-jobs/401-python",
                },
                {
                    "id": 402,
                    "position": "Terraform Infrastructure Engineer",
                    "company": "Cloud Co",
                    "location": "Brazil",
                    "description": "Manage Terraform and cloud infrastructure.",
                    "tags": ["terraform"],
                    "url": "https://remoteok.com/remote-jobs/402-terraform",
                },
                {
                    "id": 403,
                    "position": "Product Designer",
                    "company": "Design Co",
                    "location": "Brazil",
                    "description": "Create user experiences.",
                    "tags": ["design"],
                    "url": "https://remoteok.com/remote-jobs/403-design",
                },
            ],
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_remoteok_vacancies(
            BASE_SOURCE,
            filters={"tag": "python, terraform"},
            client=client,
        )

    assert [vacancy["external_id"] for vacancy in vacancies] == ["401", "402"]
