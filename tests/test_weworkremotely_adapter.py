from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.source_policy import CollectionBlockedError
from jobmatch.services.weworkremotely_adapter import (
    WEWORKREMOTELY_RSS_URL,
    WeWorkRemotelyFeedError,
    fetch_weworkremotely_vacancies,
)

NOW = datetime.now(UTC)
BASE_SOURCE = {
    "name": "We Work Remotely",
    "access_method": "rss",
    "base_url": "https://weworkremotely.com",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://weworkremotely.com/remote-job-rss-feed",
    "terms_url": "https://weworkremotely.com/terms-and-conditions",
    "robots_url": "https://weworkremotely.com/robots.txt",
    "robots_target_url": WEWORKREMOTELY_RSS_URL,
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": WEWORKREMOTELY_RSS_URL,
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>We Work Remotely: DevOps and Sysadmin</title>
    <item>
      <title>Northwind: Junior Site Reliability Engineer</title>
      <region>Anywhere in the World</region>
      <country></country>
      <state></state>
      <category>DevOps and Sysadmin</category>
      <type>Full-Time</type>
      <skills>Python, Linux, Kubernetes</skills>
      <description><![CDATA[
        <p>Build automation with <strong>Python</strong>, Linux and Docker.</p>
        <p>Support reliable production services.</p>
      ]]></description>
      <pubDate>Thu, 17 Dec 2026 10:00:00 +0000</pubDate>
      <guid>https://weworkremotely.com/remote-jobs/northwind-junior-sre</guid>
      <link>https://weworkremotely.com/remote-jobs/northwind-junior-sre</link>
    </item>
    <item>
      <title>Contoso: Senior Infrastructure Engineer</title>
      <region>USA Only</region>
      <category>DevOps and Sysadmin</category>
      <type>Contract</type>
      <skills>Terraform, AWS</skills>
      <description><![CDATA[<p>Manage cloud infrastructure with Terraform.</p>]]></description>
      <pubDate>Wed, 16 Dec 2026 09:00:00 +0000</pubDate>
      <guid>https://weworkremotely.com/remote-jobs/contoso-senior-infra</guid>
      <link>https://weworkremotely.com/remote-jobs/contoso-senior-infra</link>
    </item>
  </channel>
</rss>
"""


def test_weworkremotely_fetches_and_normalizes_public_rss() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml; charset=utf-8"},
            text=FEED,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_weworkremotely_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "level": "junior", "type": "full-time"},
            max_pages=1,
            client=client,
        )

    assert len(requests) == 1
    assert str(requests[0].url) == WEWORKREMOTELY_RSS_URL
    assert len(vacancies) == 1

    vacancy = vacancies[0]
    assert vacancy["external_id"] == "northwind-junior-sre"
    assert vacancy["title"] == "Junior Site Reliability Engineer"
    assert vacancy["company_name"] == "Northwind"
    assert vacancy["job_url"] == (
        "https://weworkremotely.com/remote-jobs/northwind-junior-sre"
    )
    assert vacancy["application_url"] == vacancy["job_url"]
    assert vacancy["location_label"] == "Anywhere in the World"
    assert vacancy["locations"] == ["Anywhere in the World"]
    assert vacancy["work_mode"] == "remoto"
    assert vacancy["level"] == "junior"
    assert "Python" in vacancy["technologies"]
    assert vacancy["published_at"] == "2026-12-17T10:00:00+00:00"
    assert vacancy["availability_status"] == "unknown"
    assert vacancy["raw_payload"]["category"] == "DevOps and Sysadmin"
    assert "Kubernetes" in vacancy["activities"]
    assert len(vacancy["description"]) <= 500


def test_weworkremotely_filters_without_matching_jobs() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml"},
            text=FEED,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_weworkremotely_vacancies(
            BASE_SOURCE,
            filters={"tag": "golang"},
            client=client,
        )

    assert vacancies == []


def test_weworkremotely_rejects_non_official_job_links() -> None:
    feed = FEED.replace(
        "https://weworkremotely.com/remote-jobs/northwind-junior-sre",
        "https://jobs.example.com/northwind-junior-sre",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml"},
            text=feed,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(WeWorkRemotelyFeedError, match="link HTTPS oficial"):
            fetch_weworkremotely_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_weworkremotely_rejects_invalid_xml_and_http_errors() -> None:
    def malformed_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml"},
            text="<rss><channel><item>",
        )

    with httpx.Client(transport=httpx.MockTransport(malformed_handler)) as client:
        with pytest.raises(WeWorkRemotelyFeedError, match="XML/RSS inválido"):
            fetch_weworkremotely_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )

    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Unavailable")

    with httpx.Client(transport=httpx.MockTransport(error_handler)) as client:
        with pytest.raises(WeWorkRemotelyFeedError, match="HTTP 503"):
            fetch_weworkremotely_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_weworkremotely_blocks_before_request_without_fresh_approval() -> None:
    source = {**BASE_SOURCE, "enabled": False}
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, headers={"content-type": "application/rss+xml"}, text=FEED)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_weworkremotely_vacancies(
                source,
                filters={"tag": "python"},
                client=client,
            )

    assert called is False


def test_weworkremotely_rejects_unreviewed_endpoint_and_unknown_filters() -> None:
    source = {
        **BASE_SOURCE,
        "robots_target_url": "https://weworkremotely.com/remote-jobs.rss",
        "robots_checked_path": "https://weworkremotely.com/remote-jobs.rss",
    }
    with pytest.raises(WeWorkRemotelyFeedError, match="endpoint aprovado"):
        fetch_weworkremotely_vacancies(
            source,
            filters={"tag": "python"},
        )

    with pytest.raises(ValueError, match="Filtros We Work Remotely"):
        fetch_weworkremotely_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "unknown": "value"},
        )


def test_weworkremotely_accepts_feed_larger_than_two_megabytes() -> None:
    large_description = "x" * 2_100_000
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><item>
  <title>Northwind: Python Platform Engineer</title>
  <category>DevOps and Sysadmin</category>
  <description><![CDATA[{large_description}]]></description>
  <guid>https://weworkremotely.com/remote-jobs/northwind-python-platform</guid>
  <link>https://weworkremotely.com/remote-jobs/northwind-python-platform</link>
</item></channel></rss>
"""
    assert 2_000_000 < len(feed.encode("utf-8")) < 10 * 1024 * 1024

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml"},
            text=feed,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_weworkremotely_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            client=client,
        )

    assert len(vacancies) == 1
    assert vacancies[0]["title"] == "Python Platform Engineer"
    assert len(vacancies[0]["description"]) <= 500


def test_weworkremotely_stops_when_feed_exceeds_ten_mebibytes() -> None:
    oversized_description = "x" * (10 * 1024 * 1024 + 1)
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><item>
  <title>Northwind: Python Platform Engineer</title>
  <description><![CDATA[{oversized_description}]]></description>
  <guid>https://weworkremotely.com/remote-jobs/northwind-python-platform</guid>
  <link>https://weworkremotely.com/remote-jobs/northwind-python-platform</link>
</item></channel></rss>
"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml"},
            text=feed,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(WeWorkRemotelyFeedError, match="limite de 10 MiB"):
            fetch_weworkremotely_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_weworkremotely_search_supports_or_alternatives() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml"},
            text=FEED,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_weworkremotely_vacancies(
            BASE_SOURCE,
            filters={"tag": "python, terraform"},
            client=client,
        )

    assert {vacancy["external_id"] for vacancy in vacancies} == {
        "northwind-junior-sre",
        "contoso-senior-infra",
    }
