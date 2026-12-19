from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.jobicy_adapter import (
    JOBICY_API_URL,
    JobicyAPIError,
    JobicyPaginationLimitError,
    fetch_jobicy_vacancies,
)

NOW = datetime.now(UTC)


def approved_source() -> dict:
    stamp = NOW.isoformat()
    return {
        "name": "Jobicy",
        "access_method": "api",
        "enabled": True,
        "compliance_status": "approved",
        "documentation_url": "https://jobicy.com/jobs-rss-feed",
        "terms_url": "https://jobicy.com/jobs-rss-feed#fair-use",
        "robots_url": "https://jobicy.com/robots.txt",
        "robots_target_url": JOBICY_API_URL,
        "robots_check_status": "allowed",
        "robots_checked_at": stamp,
        "robots_checked_path": JOBICY_API_URL,
        "terms_reviewed_at": stamp,
        "last_compliance_check_at": stamp,
        "base_url": JOBICY_API_URL,
    }


def job_payload(job_id: int = 123) -> dict:
    return {
        "id": job_id,
        "url": f"https://jobicy.com/jobs/{job_id}-python-developer",
        "jobTitle": "Python Developer",
        "companyName": "Example",
        "jobGeo": "Anywhere",
        "jobLevel": "Entry-level",
        "jobIndustry": ["Engineering"],
        "jobExcerpt": (
            "<p>Build APIs with Python, FastAPI and Docker.</p>"
            "<script>Hidden Python</script>"
        ),
        "pubDate": "2026-12-15T10:00:00+00:00",
        "salaryMin": 3000,
        "salaryMax": 5000,
        "salaryCurrency": "USD",
        "salaryPeriod": "yearly",
    }


def mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_normalizes_jobs_and_keeps_unknown_availability() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "jobicy.com"
        assert request.url.path == "/api/jobs"
        assert request.url.params["count"] == "100"
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"success": True, "jobs": [job_payload()], "nextCursor": None},
        )

    with mock_client(handler) as client:
        jobs = fetch_jobicy_vacancies(approved_source(), client=client)

    assert len(jobs) == 1
    assert jobs[0]["external_id"] == "123"
    assert jobs[0]["title"] == "Python Developer"
    assert jobs[0]["application_url"] is None
    assert jobs[0]["availability_status"] == "unknown"
    assert jobs[0]["salary_currency"] == "USD"
    assert jobs[0]["technologies"] == ["Docker", "FastAPI", "Python"]
    assert jobs[0]["locations"] == []
    assert "Hidden" not in jobs[0]["description"]
    assert jobs[0]["raw_payload"]["salaryPeriod"] == "yearly"


def test_fetch_paginates_with_opaque_cursor_and_deduplicates_ids() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={"success": True, "jobs": [job_payload(1)], "nextCursor": "opaque+/="},
            )
        assert request.url.params["cursor"] == "opaque+/="
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"success": True, "jobs": [job_payload(1), job_payload(2)], "nextCursor": None},
        )

    waits: list[float] = []
    with mock_client(handler) as client:
        jobs = fetch_jobicy_vacancies(approved_source(), client=client, sleeper=waits.append)

    assert waits == [1.0]
    assert len(requests) == 2
    assert [job["external_id"] for job in jobs] == ["1", "2"]


def test_disabled_source_is_blocked_before_network_request() -> None:
    source = approved_source()
    source["enabled"] = False

    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("A rede não deveria ser chamada para uma fonte desativada.")

    with mock_client(handler) as client:
        with pytest.raises(RuntimeError, match="coleta desativada"):
            fetch_jobicy_vacancies(source, client=client)


def test_wrong_endpoint_is_rejected() -> None:
    source = approved_source()
    source["base_url"] = "https://example.com/api/jobs"

    with pytest.raises(JobicyAPIError, match="endpoint oficial"):
        fetch_jobicy_vacancies(source)


def test_rate_limit_retries_same_page_and_honors_retry_after() -> None:
    requests: list[httpx.Request] = []
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, headers={"Retry-After": "60"})

    with mock_client(handler) as client:
        with pytest.raises(JobicyAPIError) as error:
            fetch_jobicy_vacancies(
                approved_source(),
                client=client,
                sleeper=waits.append,
            )

    assert len(requests) == 3
    assert waits == [60.0, 60.0]
    assert error.value.status_code == 429
    assert error.value.retry_after == "60"


def test_start_cursor_is_sent_to_jobicy_api() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["cursor"] == "opaque-cursor"
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"success": True, "jobs": [job_payload(10)], "nextCursor": None},
        )

    with mock_client(handler) as client:
        jobs = fetch_jobicy_vacancies(
            approved_source(),
            max_pages=1,
            client=client,
            start_cursor="opaque-cursor",
        )

    assert len(jobs) == 1
    assert jobs[0]["external_id"] == "10"


def test_pagination_limit_is_explicit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"success": True, "jobs": [], "nextCursor": "next-page"},
        )

    with mock_client(handler) as client:
        with pytest.raises(JobicyPaginationLimitError):
            fetch_jobicy_vacancies(approved_source(), max_pages=1, client=client)

    with mock_client(handler) as client:
        partial = fetch_jobicy_vacancies(
            approved_source(),
            max_pages=1,
            client=client,
            allow_partial=True,
        )

    assert partial == []
    assert getattr(partial, "is_partial", False) is True
    assert partial.next_cursor == "next-page"



@pytest.mark.parametrize(
    ("filters", "message"),
    [
        ({"level": "internship"}, "level contém nível não suportado"),
        ({"type": "director"}, "type contém tipo de contratação não suportado"),
        ({"order": "salary"}, "ordenação solicitada"),
        ({"order": "match"}, "exige o filtro tag"),
        ({"employer": "Example Company"}, "employer precisa usar slug"),
    ],
)
def test_invalid_jobicy_filters_are_rejected(filters: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        fetch_jobicy_vacancies(approved_source(), filters=filters)


def test_supported_jobicy_filters_are_sent_to_api() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["tag"] == "python"
        assert request.url.params["level"] == "junior"
        assert request.url.params["type"] == "internship"
        assert request.url.params["order"] == "match"
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"success": True, "jobs": [], "nextCursor": None},
        )

    with mock_client(handler) as client:
        jobs = fetch_jobicy_vacancies(
            approved_source(),
            filters={
                "tag": "python",
                "level": "junior",
                "type": "internship",
                "order": "match",
            },
            client=client,
        )

    assert jobs == []


def test_multi_word_jobicy_search_uses_shared_local_and_matching() -> None:
    first = job_payload(201)
    first["jobTitle"] = "DevOps Python Engineer"
    first["jobExcerpt"] = (
        "<p>Build automation with Python and manage DevOps infrastructure.</p>"
    )
    second = job_payload(202)
    second["jobTitle"] = "Python Developer"
    second["jobExcerpt"] = "<p>Build APIs with Python and FastAPI.</p>"

    def handler(request: httpx.Request) -> httpx.Response:
        assert "tag" not in request.url.params
        assert "order" not in request.url.params
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"success": True, "jobs": [first, second], "nextCursor": None},
        )

    with mock_client(handler) as client:
        vacancies = fetch_jobicy_vacancies(
            approved_source(),
            filters={"tag": "python devops", "order": "match"},
            max_pages=1,
            client=client,
        )

    assert [vacancy["external_id"] for vacancy in vacancies] == ["201"]


def test_jobicy_or_query_uses_shared_local_alternatives() -> None:
    python_job = job_payload(301)
    python_job["jobTitle"] = "Python Developer"
    python_job["jobExcerpt"] = "<p>Build APIs with Python and FastAPI.</p>"
    devops_job = job_payload(302)
    devops_job["jobTitle"] = "DevOps Engineer"
    devops_job["jobExcerpt"] = "<p>Manage Linux and Kubernetes infrastructure.</p>"
    unrelated_job = job_payload(303)
    unrelated_job["jobTitle"] = "Product Designer"
    unrelated_job["jobExcerpt"] = "<p>Design user experiences and prototypes.</p>"

    def handler(request: httpx.Request) -> httpx.Response:
        assert "tag" not in request.url.params
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "success": True,
                "jobs": [python_job, devops_job, unrelated_job],
                "nextCursor": None,
            },
        )

    with mock_client(handler) as client:
        vacancies = fetch_jobicy_vacancies(
            approved_source(),
            filters={"tag": "python, devops"},
            max_pages=1,
            client=client,
        )

    assert [vacancy["external_id"] for vacancy in vacancies] == ["301", "302"]
