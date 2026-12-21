from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.arbeitnow_adapter import (
    ARBEITNOW_API_URL,
    ArbeitnowAPIError,
    ArbeitnowPartialResults,
    fetch_arbeitnow_vacancies,
)
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
BASE_SOURCE = {
    "name": "Arbeitnow",
    "access_method": "api",
    "base_url": "https://www.arbeitnow.com",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://www.arbeitnow.com/blog/job-board-api",
    "terms_url": "https://www.arbeitnow.com/terms",
    "robots_url": "https://www.arbeitnow.com/robots.txt",
    "robots_target_url": ARBEITNOW_API_URL,
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": ARBEITNOW_API_URL,
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}


def _job(**overrides):
    payload = {
        "slug": "remote-python-engineer-123",
        "company_name": "Example GmbH",
        "title": "Senior Remote Python Engineer",
        "description": "<p>Build software with Python, FastAPI, Linux and PostgreSQL.</p>",
        "remote": True,
        "url": "https://www.arbeitnow.com/jobs/companies/example/remote-python-engineer-123",
        "tags": ["python", "backend", "devops"],
        "job_types": ["Full-time"],
        "location": "Germany",
        "created_at": 1_797_500_000,
    }
    return {**payload, **overrides}


def test_arbeitnow_fetches_and_normalizes_public_jobs():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"data": [_job()], "links": {"next": None}},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_arbeitnow_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "level": "senior", "type": "full-time"},
            max_pages=3,
            client=client,
        )

    assert len(requests) == 1
    assert requests[0].url == httpx.URL(ARBEITNOW_API_URL)
    assert len(vacancies) == 1
    vacancy = vacancies[0]
    assert vacancy["external_id"] == "remote-python-engineer-123"
    assert vacancy["title"] == "Senior Remote Python Engineer"
    assert vacancy["company_name"] == "Example GmbH"
    assert vacancy["job_url"] == _job()["url"]
    assert vacancy["application_url"] == vacancy["job_url"]
    assert vacancy["work_mode"] == "remoto"
    assert vacancy["location_label"] == "Germany"
    assert vacancy["level"] == "senior"
    assert {"FastAPI", "Linux", "PostgreSQL", "Python"} <= set(vacancy["technologies"])
    assert vacancy["published_at"] == "2026-12-17T09:33:20+00:00"
    assert vacancy["availability_status"] == "unknown"


def test_arbeitnow_uses_pagination_and_marks_bounded_results_partial():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        page = int(request.url.params.get("page", "1"))
        next_page = (
            f"{ARBEITNOW_API_URL}?page={page + 1}"
            if page < 4
            else None
        )
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "data": [
                    _job(
                        slug=f"remote-python-engineer-{page}",
                        url=f"https://www.arbeitnow.com/jobs/companies/example/python-{page}",
                    )
                ],
                "links": {"next": next_page},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_arbeitnow_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            max_pages=2,
            client=client,
        )

    assert len(requests) == 2
    assert [request.url.params.get("page", "1") for request in requests] == ["1", "2"]
    assert isinstance(vacancies, ArbeitnowPartialResults)
    assert [item["external_id"] for item in vacancies] == [
        "remote-python-engineer-1",
        "remote-python-engineer-2",
    ]


def test_arbeitnow_empty_next_link_marks_collection_complete():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"data": [_job()], "links": {"next": None}},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_arbeitnow_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            max_pages=3,
            client=client,
        )

    assert len(vacancies) == 1
    assert not isinstance(vacancies, ArbeitnowPartialResults)


def test_arbeitnow_blocks_before_request_without_fresh_approval():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"data": [], "links": {"next": None}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_arbeitnow_vacancies(
                {**BASE_SOURCE, "enabled": False},
                filters={"tag": "python"},
                client=client,
            )

    assert called is False


def test_arbeitnow_rejects_non_official_job_urls():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "data": [
                    _job(url="https://fake.example/jobs/companies/example/python")
                ],
                "links": {"next": None},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ArbeitnowAPIError, match="link HTTPS oficial"):
            fetch_arbeitnow_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_arbeitnow_rejects_unknown_filters():
    with pytest.raises(ValueError, match="Filtros Arbeitnow"):
        fetch_arbeitnow_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "unknown": "value"},
        )
