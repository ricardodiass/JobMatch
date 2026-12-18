from datetime import UTC, datetime

import httpx
import pytest

from jobmatch.services.empregando_brasil_adapter import (
    EMPREGANDO_BRASIL_FEED_URL,
    EmpregandoBrasilFeedError,
    fetch_empregando_brasil_vacancies,
)
from jobmatch.services.source_policy import CollectionBlockedError

NOW = datetime.now(UTC)
BASE_SOURCE = {
    "name": "Empregando Brasil",
    "access_method": "xml",
    "base_url": "https://empregandobrasil.com.br",
    "enabled": True,
    "compliance_status": "approved",
    "documentation_url": "https://empregandobrasil.com.br/parceiros/",
    "terms_url": "https://empregandobrasil.com.br/termos/",
    "robots_url": "https://empregandobrasil.com.br/robots.txt",
    "robots_target_url": EMPREGANDO_BRASIL_FEED_URL,
    "robots_check_status": "allowed",
    "robots_checked_at": NOW,
    "robots_checked_path": EMPREGANDO_BRASIL_FEED_URL,
    "terms_reviewed_at": NOW,
    "last_compliance_check_at": NOW,
}

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<jobs>
  <job>
    <id>BR-2026-001</id>
    <title>Estágio em Desenvolvimento Python</title>
    <company>Empresa de Tecnologia</company>
    <city>Brasília</city>
    <state>DF</state>
    <country>BR</country>
    <workmode>híbrido</workmode>
    <jobtype>Estágio</jobtype>
    <published>2026-12-17</published>
    <created>2026-12-17T09:30:00-03:00</created>
    <url>https://empregandobrasil.com.br/vagas/br-2026-001</url>
    <description><![CDATA[
      <p>Estágio para apoiar desenvolvimento de APIs com Python e FastAPI.</p>
      <p>Conhecimentos em Linux e PostgreSQL são diferenciais.</p>
    ]]></description>
  </job>
  <job>
    <id>BR-2026-002</id>
    <title>Analista de Infraestrutura Sênior</title>
    <company>Outra Empresa</company>
    <city>São Paulo</city>
    <state>SP</state>
    <country>BR</country>
    <workmode>presencial</workmode>
    <jobtype>CLT</jobtype>
    <published>2026-12-16</published>
    <url>https://careers.example.com/jobs/infra-senior</url>
    <description><![CDATA[
      <p>Administração de servidores Linux, Docker e Kubernetes.</p>
    ]]></description>
  </job>
</jobs>
"""


def test_empregando_brasil_fetches_and_normalizes_official_xml() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "application/xml; charset=utf-8"},
            text=FEED,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_empregando_brasil_vacancies(
            BASE_SOURCE,
            filters={"tag": "python", "level": "entry-level", "type": "internship"},
            max_pages=1,
            client=client,
        )

    assert len(requests) == 1
    assert str(requests[0].url) == EMPREGANDO_BRASIL_FEED_URL
    assert len(vacancies) == 1

    vacancy = vacancies[0]
    assert vacancy["external_id"] == "BR-2026-001"
    assert vacancy["title"] == "Estágio em Desenvolvimento Python"
    assert vacancy["company_name"] == "Empresa de Tecnologia"
    assert vacancy["job_url"] == (
        "https://empregandobrasil.com.br/vagas/br-2026-001"
    )
    assert vacancy["application_url"] == vacancy["job_url"]
    assert vacancy["location_label"] == "Brasília - DF, Brasil"
    assert vacancy["locations"] == ["Brasília", "DF", "Brasil"]
    assert vacancy["work_mode"] == "híbrido"
    assert vacancy["activities"] == ["internship"]
    assert vacancy["level"] == "entry-level"
    assert "Python" in vacancy["technologies"]
    assert vacancy["published_at"] == "2026-12-17T00:00:00+00:00"
    assert vacancy["availability_status"] == "unknown"
    assert len(vacancy["description"]) <= 500
    assert vacancy["raw_payload"]["country"] == "BR"
    assert vacancy["raw_payload"]["work_mode"] == "híbrido"
    assert vacancy["raw_payload"]["job_type"] == "Estágio"


def test_empregando_brasil_filters_jobs_locally() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            text=FEED,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_empregando_brasil_vacancies(
            BASE_SOURCE,
            filters={"tag": "inexistente"},
            client=client,
        )

    assert vacancies == []


def test_empregando_brasil_rejects_invalid_links_and_xml() -> None:
    invalid_link = FEED.replace(
        "https://empregandobrasil.com.br/vagas/br-2026-001",
        "http://empregandobrasil.com.br/vagas/br-2026-001",
    )

    def bad_link_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            text=invalid_link,
        )

    with httpx.Client(transport=httpx.MockTransport(bad_link_handler)) as client:
        with pytest.raises(EmpregandoBrasilFeedError, match="link HTTPS válido"):
            fetch_empregando_brasil_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )

    def invalid_xml_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            text="<jobs><job>",
        )

    with httpx.Client(transport=httpx.MockTransport(invalid_xml_handler)) as client:
        with pytest.raises(EmpregandoBrasilFeedError, match="XML .* inválido"):
            fetch_empregando_brasil_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_empregando_brasil_rejects_non_xml_and_http_errors() -> None:
    def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<html/>")

    with httpx.Client(transport=httpx.MockTransport(html_handler)) as client:
        with pytest.raises(EmpregandoBrasilFeedError, match="não retornou conteúdo XML"):
            fetch_empregando_brasil_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )

    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Unavailable")

    with httpx.Client(transport=httpx.MockTransport(error_handler)) as client:
        with pytest.raises(EmpregandoBrasilFeedError, match="HTTP 503"):
            fetch_empregando_brasil_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_empregando_brasil_blocks_before_request_without_fresh_approval() -> None:
    source = {**BASE_SOURCE, "enabled": False}
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            text=FEED,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionBlockedError):
            fetch_empregando_brasil_vacancies(
                source,
                filters={"tag": "python"},
                client=client,
            )

    assert called is False


def test_empregando_brasil_rejects_unreviewed_endpoint_and_invalid_filters() -> None:
    source = {
        **BASE_SOURCE,
        "robots_target_url": "https://empregandobrasil.com.br/feeds/jobs.xml",
        "robots_checked_path": "https://empregandobrasil.com.br/feeds/jobs.xml",
    }
    with pytest.raises(EmpregandoBrasilFeedError, match="endpoint aprovado"):
        fetch_empregando_brasil_vacancies(
            source,
            filters={"tag": "python"},
        )

    with pytest.raises(ValueError, match="apenas uma consulta"):
        fetch_empregando_brasil_vacancies(
            BASE_SOURCE,
            max_pages=2,
        )

    with pytest.raises(ValueError, match="Filtros Empregando Brasil"):
        fetch_empregando_brasil_vacancies(
            BASE_SOURCE,
            filters={"unknown": "value"},
        )


def test_empregando_brasil_accepts_feed_larger_than_five_megabytes() -> None:
    padding = "x" * (6 * 1024 * 1024)
    large_feed = FEED.replace("<jobs>", f"<jobs><!--{padding}-->")
    assert len(large_feed.encode("utf-8")) > 5 * 1024 * 1024

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/xml; charset=utf-8"},
            text=large_feed,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_empregando_brasil_vacancies(
            BASE_SOURCE,
            filters={"tag": "python"},
            client=client,
        )

    assert len(vacancies) == 1
    assert vacancies[0]["external_id"] == "BR-2026-001"


def test_empregando_brasil_stops_when_stream_exceeds_configured_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("jobmatch.services.empregando_brasil_adapter._MAX_RESPONSE_BYTES", 128)

    class OversizedStream(httpx.SyncByteStream):
        def __iter__(self):
            yield b"<jobs>"
            yield b" " * (64 * 1024)
            pytest.fail("O adaptador deveria interromper a leitura ao exceder o limite.")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            stream=OversizedStream(),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(EmpregandoBrasilFeedError, match="limite de 128 MiB"):
            fetch_empregando_brasil_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_empregando_brasil_rejects_xml_entity_declarations() -> None:
    malicious_feed = """<?xml version="1.0"?>
<!DOCTYPE jobs [<!ENTITY injected "unexpected">]>
<jobs />
"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            text=malicious_feed,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(EmpregandoBrasilFeedError, match="DTD/ENTITY"):
            fetch_empregando_brasil_vacancies(
                BASE_SOURCE,
                filters={"tag": "python"},
                client=client,
            )


def test_empregando_brasil_search_requires_all_terms_in_a_phrase() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            text=FEED,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vacancies = fetch_empregando_brasil_vacancies(
            BASE_SOURCE,
            filters={"tag": "python linux"},
            client=client,
        )

    assert [vacancy["external_id"] for vacancy in vacancies] == ["BR-2026-001"]
