from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.huork_adapter import (
    HUORK_API_URL,
    HuorkAPIError,
    HuorkPartialResults,
    _PAGE_CACHE,
    _cached_page,
    fetch_huork_vacancies,
)
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
BASE_SOURCE = {
    "name": "Huork",
    "access_method": "api",
    "base_url": "https://www.huork.com",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://www.huork.com/widgets/",
    "terms_url": "https://www.huork.com/terms-of-use/?lang=pt-br",
    "robots_url": "https://www.huork.com/robots.txt",
    "robots_target_url": HUORK_API_URL,
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": HUORK_API_URL,
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}


def _job(**overrides):
    payload = {
        "id": 12345,
        "title": "Desenvolvedor Python Júnior",
        "company": "Example Tecnologia",
        "country": "BR",
        "region_code": "DF",
        "city": "Brasília",
        "category": "Tecnologia",
        "contract": "CLT - Tempo integral",
        "workplace": "remote",
        "salary_min": 4000,
        "salary_max": 6000,
        "currency": "BRL",
        "salary_period": "monthly",
        "description": "<p>Desenvolver APIs com Python, FastAPI e Linux.</p>",
        "requirements": "<p>Conhecimento em PostgreSQL.</p>",
        "benefits": "<p>Trabalho remoto.</p>",
        "published_at": "2026-12-20T10:00:00Z",
        "expires_at": "2027-01-20T00:00:00Z",
        "url": "https://www.huork.com/br/job/12345/desenvolvedor-python/",
    }
    return {**payload, **overrides}


def test_huork_fetches_and_normalizes_brazilian_jobs():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"jobs": [_job()], "pages": 1, "total": 1},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_huork_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "level": "junior"},
            max_pages=3,
            client=client,
            now=NOW,
        )

    assert len(requests) == 1
    assert requests[0].url.path == "/api/jobs/"
    assert requests[0].url.params["country"] == "BR"
    assert requests[0].url.params["limit"] == "50"
    assert requests[0].url.params["page"] == "1"
    assert requests[0].url.params["q"] == "python"
    assert len(vacancies) == 1
    vacancy = vacancies[0]
    assert vacancy["external_id"] == "12345"
    assert vacancy["title"] == "Desenvolvedor Python Júnior"
    assert vacancy["company_name"] == "Example Tecnologia"
    assert vacancy["job_url"] == _job()["url"]
    assert vacancy["application_url"] == vacancy["job_url"]
    assert vacancy["location_label"] == "Brasília - DF - Brasil"
    assert vacancy["locations"] == ["Brasília", "DF", "Brasil"]
    assert vacancy["work_mode"] == "remoto"
    assert vacancy["salary_min"] == 4000
    assert vacancy["salary_max"] == 6000
    assert vacancy["salary_currency"] == "BRL"
    assert vacancy["published_at"] == "2026-12-20T10:00:00+00:00"
    assert {"FastAPI", "Linux", "PostgreSQL", "Python"} <= set(vacancy["technologies"])
    assert vacancy["availability_status"] == "unknown"
    assert "Desenvolver APIs" in vacancy["description"]


def test_huork_skips_expired_jobs_and_marks_bounded_results_partial():
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "jobs": [
                    _job(id=page, url=f"https://www.huork.com/br/job/{page}/python/"),
                    _job(
                        id=page + 100,
                        title="Expired Developer",
                        expires_at="2026-12-20T00:00:00Z",
                        url=f"https://www.huork.com/br/job/{page + 100}/expired/",
                    ),
                ],
                "pages": 5,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_huork_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            max_pages=3,
            client=client,
            now=NOW,
        )

    assert isinstance(vacancies, HuorkPartialResults)
    assert [item["external_id"] for item in vacancies] == ["1", "2", "3"]
    assert vacancies.is_partial is True


def test_huork_cache_uses_etag_and_revalidates_after_expiry():
    cache_key = ("python", "BR", 1)
    _PAGE_CACHE.clear()
    first_response = httpx.Response(
        200,
        headers={
            "content-type": "application/json",
            "ETag": '"jobs-v1"',
            "Cache-Control": "public, max-age=3600",
        },
        json={"jobs": [_job()], "pages": 1},
    )

    payload = _cached_page(cache_key, response=first_response, now=NOW)
    cached = _cached_page(
        cache_key,
        now=NOW.replace(hour=12) + __import__("datetime").timedelta(minutes=30),
    )
    assert payload == cached
    assert _PAGE_CACHE[cache_key][1] == '"jobs-v1"'

    not_modified = httpx.Response(304, headers={"ETag": '"jobs-v1"'})
    refreshed = _cached_page(
        cache_key,
        response=not_modified,
        now=NOW + __import__("datetime").timedelta(hours=2),
    )
    assert refreshed == payload
    assert _PAGE_CACHE[cache_key][0] == NOW + __import__("datetime").timedelta(hours=3)
    _PAGE_CACHE.clear()


def test_huork_blocks_before_request_without_fresh_approval():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"jobs": [], "pages": 1})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_huork_vacancies(
                {**BASE_SOURCE, "enabled": False},
                filters={"tag": "python"},
                client=client,
            )

    assert called is False


def test_huork_rejects_wrong_robots_target_before_request():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"jobs": [], "pages": 1})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HuorkAPIError, match="endpoint aprovado"):
            fetch_huork_vacancies(
                {**BASE_SOURCE, "robots_target_url": "https://www.huork.com/api/other"},
                filters={"tag": "python"},
                client=client,
            )

    assert called is False


def test_huork_rejects_non_official_job_urls():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"jobs": [_job(url="https://fake.example/job/123")], "pages": 1},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HuorkAPIError, match="link HTTPS oficial"):
            fetch_huork_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
                now=NOW,
            )


def test_huork_rejects_unknown_filters():
    with pytest.raises(ValueError, match="Filtros Huork"):
        fetch_huork_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "unknown": "value"},
            now=NOW,
        )
