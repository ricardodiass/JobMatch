from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.himalayas_adapter import (
    HIMALAYAS_SEARCH_URL,
    HimalayasAPIError,
    HimalayasPartialResults,
    fetch_himalayas_vacancies,
)
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
FUTURE_EPOCH = 1_798_761_600
BASE_SOURCE = {
    "name": "Himalayas",
    "access_method": "api",
    "base_url": "https://himalayas.app",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://himalayas.app/api",
    "terms_url": "https://himalayas.app/docs/remote-jobs-api",
    "robots_url": "https://himalayas.app/robots.txt",
    "robots_target_url": HIMALAYAS_SEARCH_URL,
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": HIMALAYAS_SEARCH_URL,
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}


def _job(**overrides):
    payload = {
        "title": "Remote Python Engineer",
        "guid": "https://himalayas.app/companies/example/jobs/remote-python-engineer",
        "applicationLink": (
            "https://himalayas.app/companies/example/jobs/remote-python-engineer"
            "?utm_source=api"
        ),
        "companyName": "Example Remote",
        "companySlug": "example",
        "employmentType": "Full Time",
        "seniority": ["Mid-level"],
        "locationRestrictions": ["BR"],
        "timezoneRestrictions": ["UTC-3"],
        "categories": ["Software Engineering"],
        "parentCategories": ["Engineering"],
        "minSalary": 50000,
        "maxSalary": 80000,
        "salaryPeriod": "year",
        "currency": "USD",
        "pubDate": 1_797_500_000,
        "expiryDate": FUTURE_EPOCH,
        "description": "<p>Build APIs with Python, FastAPI, PostgreSQL and Linux.</p>",
        "excerpt": "Remote engineering role.",
    }
    return {**payload, **overrides}


def test_himalayas_fetches_and_normalizes_remote_jobs_preserving_apply_link():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        jobs = [_job()] if request.url.params["page"] == "1" else []
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"jobs": jobs},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_himalayas_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "level": "midweight", "type": "full-time"},
            max_pages=3,
            client=client,
            now=NOW,
        )

    assert len(requests) == 2
    assert requests[0].url.path == "/jobs/api/search"
    assert requests[0].url.params["country"] == "BR"
    assert requests[0].url.params["q"] == "python"
    assert requests[0].url.params["seniority"] == "Mid-level"
    assert requests[0].url.params["employment_type"] == "Full Time"
    assert len(vacancies) == 1
    vacancy = vacancies[0]
    assert vacancy["title"] == "Remote Python Engineer"
    assert vacancy["company_name"] == "Example Remote"
    assert vacancy["job_url"] == _job()["guid"]
    assert vacancy["application_url"] == _job()["applicationLink"]
    assert vacancy["work_mode"] == "remoto"
    assert vacancy["locations"] == ["Brasil"]
    assert vacancy["level"] == "midweight"
    assert vacancy["salary_min"] == 50000
    assert vacancy["salary_max"] == 80000
    assert vacancy["salary_currency"] == "USD"
    assert {"FastAPI", "Linux", "PostgreSQL", "Python"} <= set(vacancy["technologies"])
    assert vacancy["availability_status"] == "unknown"


def test_himalayas_skips_expired_and_marks_page_cap_as_partial():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "jobs": [
                    _job(
                        guid=(
                            "https://himalayas.app/companies/example/jobs/"
                            f"{request.url.params['page']}"
                        )
                    ),
                    _job(
                        title="Expired role",
                        guid="https://himalayas.app/companies/example/jobs/expired",
                        expiryDate=1_700_000_000,
                    ),
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_himalayas_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            max_pages=2,
            client=client,
            now=NOW,
        )

    assert isinstance(vacancies, HimalayasPartialResults)
    assert [item["title"] for item in vacancies] == [
        "Remote Python Engineer",
        "Remote Python Engineer",
    ]
    assert vacancies.is_partial is True


def test_himalayas_empty_page_marks_collection_complete():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        jobs = [_job()] if len(calls) == 1 else []
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"jobs": jobs},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_himalayas_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            max_pages=3,
            client=client,
            now=NOW,
        )

    assert len(vacancies) == 1
    assert not isinstance(vacancies, HimalayasPartialResults)
    assert len(calls) == 2


def test_himalayas_blocks_before_request_without_fresh_approval():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"jobs": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_himalayas_vacancies(
                {**BASE_SOURCE, "enabled": False},
                filters={"tag": "python"},
                client=client,
                now=NOW,
            )

    assert called is False


def test_himalayas_rejects_non_official_job_guid():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"jobs": [_job(guid="https://fake.example/jobs/123")]},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HimalayasAPIError, match="link HTTPS oficial"):
            fetch_himalayas_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
                now=NOW,
            )


def test_himalayas_rejects_non_official_application_link():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"jobs": [_job(applicationLink="https://jobs.example.com/apply/123")]},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HimalayasAPIError, match="applicationLink"):
            fetch_himalayas_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
                now=NOW,
            )


def test_himalayas_rejects_unknown_filters():
    with pytest.raises(ValueError, match="Filtros Himalayas"):
        fetch_himalayas_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "unknown": "value"},
            now=NOW,
        )
