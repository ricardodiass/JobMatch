"""Compliant client for the public Jobicy remote-jobs API.

Collection is allowed only after the persisted source passes the existing
fail-closed documentation, terms and exact robots.txt policy.
"""

import re
from collections.abc import Callable, Mapping
from html.parser import HTMLParser
from time import sleep as sleep_seconds
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.profile_builder import SKILL_PATTERNS
from jobmatch.services.search_query import (
    is_native_single_tag_query,
    search_query_matches,
)
from jobmatch.services.source_policy import ensure_source_collection_allowed

JOBICY_API_URL = "https://jobicy.com/api/jobs"
_ALLOWED_FILTERS = {"geo", "industry", "tag", "level", "type", "employer", "order"}
_ALLOWED_LEVELS = {"director", "entry-level", "junior", "midweight", "senior"}
_ALLOWED_TYPES = {"contract", "full-time", "internship", "part-time"}
_ALLOWED_ORDERS = {"newest", "match", "title-az", "title-za"}
_MAX_PAGE_SIZE = 100
_MAX_PAGES = 10
_MAX_RETRIES = 3


class JobicyAPIError(RuntimeError):
    """Raised when Jobicy returns an invalid or unsuccessful API response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class JobicyPaginationLimitError(JobicyAPIError):
    """Raised instead of silently returning an incomplete cursor traversal."""


class JobicyPartialResults(list[dict[str, Any]]):
    """A bounded page set explicitly marked as incomplete for scheduled collection."""

    is_partial = True

    def __init__(
        self,
        values: list[dict[str, Any]],
        *,
        next_cursor: str | None = None,
    ) -> None:
        super().__init__(values)
        self.next_cursor = next_cursor


def _validate_source(source: Mapping[str, Any]) -> None:
    ensure_source_collection_allowed(dict(source))
    configured_url = str(source.get("base_url") or "").rstrip("/")
    parsed = urlparse(configured_url)
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https",
        "jobicy.com",
        "/api/jobs",
    ):
        raise JobicyAPIError(
            "A URL configurada para Jobicy não corresponde ao endpoint oficial."
        )
    if source.get("robots_target_url") != JOBICY_API_URL:
        raise JobicyAPIError(
            "O endpoint aprovado no robots.txt não corresponde à API Jobicy."
        )


class _DescriptionTextParser(HTMLParser):
    """Extract readable description text while excluding scripts and styles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.casefold()
        if tag in {"script", "style"}:
            self._ignored_tags.append(tag)
        elif not self._ignored_tags and tag in {
            "p",
            "br",
            "li",
            "div",
            "h1",
            "h2",
            "h3",
        }:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.casefold()
        if tag in {"script", "style"} and tag in self._ignored_tags:
            self._ignored_tags.remove(tag)
        elif not self._ignored_tags and tag in {
            "p",
            "br",
            "li",
            "div",
            "h1",
            "h2",
            "h3",
        }:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._ignored_tags and data.strip():
            self.parts.append(data.strip())


def _extract_description_text(value: str) -> str:
    parser = _DescriptionTextParser()
    parser.feed(value)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def _extract_technologies(description: str) -> list[str]:
    """Find technologies from the existing explicit profile vocabulary."""
    found = []
    for skill, patterns in SKILL_PATTERNS.items():
        if any(re.search(pattern, description, re.IGNORECASE) for pattern in patterns):
            found.append(skill)
    return sorted(found)


def _normalize_job(job: Mapping[str, Any]) -> dict[str, Any]:
    external_id = job.get("id")
    title = str(job.get("jobTitle") or "").strip()
    raw_url = str(job.get("url") or "").strip()
    parsed_url = urlparse(raw_url)
    if (
        external_id is None
        or not title
        or parsed_url.scheme != "https"
        or parsed_url.hostname not in {"jobicy.com", "www.jobicy.com"}
    ):
        raise JobicyAPIError(
            "A API Jobicy retornou uma vaga sem ID, título ou URL oficial válida."
        )

    geo = str(job.get("jobGeo") or "").strip()
    unrestricted_geo = geo.casefold() in {
        "anywhere",
        "worldwide",
        "world wide",
        "global",
    }
    description = str(job.get("jobDescription") or job.get("jobExcerpt") or "")
    plain_description = _extract_description_text(description)
    level = str(job.get("jobLevel") or "").strip()
    if level.casefold() == "any":
        level = ""

    return {
        "external_id": str(external_id),
        "title": title,
        "company_name": str(job.get("companyName") or "Não informado").strip(),
        "job_url": raw_url,
        # The public API keeps applications on the Jobicy listing URL.
        "application_url": None,
        "description": plain_description,
        "location_label": geo or None,
        "locations": [geo] if geo and not unrestricted_geo else [],
        "work_mode": "remote",
        "level": level or None,
        # jobIndustry is a category label, not an activity requirement.
        "activities": [],
        "technologies": _extract_technologies(plain_description),
        "published_at": job.get("pubDate"),
        "salary_min": job.get("salaryMin"),
        "salary_max": job.get("salaryMax"),
        "salary_currency": str(job.get("salaryCurrency") or "").strip() or None,
        # Feed membership alone is not proof that a listing remains open.
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": dict(job),
    }


def _retry_delay(response: httpx.Response) -> float:
    value = response.headers.get("Retry-After", "1").strip()
    try:
        return max(1.0, float(value))
    except ValueError:
        return 1.0


def _get_page(
    client: httpx.Client,
    params: dict[str, Any],
    *,
    sleeper: Callable[[float], None],
) -> httpx.Response:
    """Retry the same page on temporary rate-limit/service errors only."""
    response: httpx.Response | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            response = client.get(
                JOBICY_API_URL,
                params=params,
                headers={
                    "Accept": "application/json",
                    "User-Agent": settings.user_agent,
                },
            )
        except httpx.HTTPError as exc:
            raise JobicyAPIError(
                f"Falha de comunicação com Jobicy: {exc.__class__.__name__}."
            ) from exc

        if response.status_code not in {429, 503}:
            return response
        if attempt == _MAX_RETRIES - 1:
            break
        sleeper(_retry_delay(response))

    assert response is not None
    raise JobicyAPIError(
        f"Jobicy não aceitou a consulta após {_MAX_RETRIES} tentativas "
        f"(HTTP {response.status_code}).",
        status_code=response.status_code,
        retry_after=response.headers.get("Retry-After"),
    )


def fetch_jobicy_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 5,
    client: httpx.Client | None = None,
    sleeper: Callable[[float], None] = sleep_seconds,
    allow_partial: bool = False,
    start_cursor: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch and normalize Jobicy listings after the source compliance gate.

    Supported API filters are only geo, industry and tag. Cursor values remain
    opaque, filters stay unchanged across pages and requests are sequential.
    """
    _validate_source(source)
    if not 1 <= max_pages <= _MAX_PAGES:
        raise ValueError(f"max_pages deve estar entre 1 e {_MAX_PAGES}.")

    query_filters = dict(filters or {})
    unknown_filters = set(query_filters) - _ALLOWED_FILTERS
    if unknown_filters:
        raise ValueError(
            "Filtros Jobicy não reconhecidos pela API: "
            f"{', '.join(sorted(unknown_filters))}."
        )
    for key, value in query_filters.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"O filtro {key} precisa ser um texto não vazio.")
        values = [item.strip().casefold() for item in value.split(",")]
        if key == "tag" and (
            not 2 <= len(value.strip()) <= 140 or any(len(item) < 2 for item in values)
        ):
            raise ValueError(
                "O filtro tag precisa ter entre 2 e 140 caracteres; "
                "cada alternativa deve ter ao menos 2 caracteres."
            )
        if key in {"geo", "industry", "employer"} and any(
            not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", item)
            for item in values
        ):
            raise ValueError(f"O filtro {key} precisa usar slug(s) válido(s).")
        if key == "level" and (
            len(values) > 10 or any(item not in _ALLOWED_LEVELS for item in values)
        ):
            raise ValueError("O filtro level contém nível não suportado pela Jobicy.")
        if key == "type" and (
            len(values) > 10 or any(item not in _ALLOWED_TYPES for item in values)
        ):
            raise ValueError("O filtro type contém tipo de contratação não suportado pela Jobicy.")
        if key == "order" and value.strip().casefold() not in _ALLOWED_ORDERS:
            raise ValueError("A ordenação solicitada não é suportada pela Jobicy.")
    if query_filters.get("order") == "match" and not query_filters.get("tag"):
        raise ValueError("A ordenação por relevância exige o filtro tag.")

    api_filters = dict(query_filters)
    search_tag = str(query_filters.get("tag") or "")
    if search_tag and not is_native_single_tag_query(search_tag):
        # The API tag parameter is suited to individual tags, not AND phrases.
        api_filters.pop("tag", None)
        if api_filters.get("order") == "match":
            api_filters.pop("order", None)

    if start_cursor is not None and (
        not isinstance(start_cursor, str) or not 1 <= len(start_cursor) <= 2048
    ):
        raise ValueError("O cursor inicial da Jobicy é inválido.")

    params: dict[str, Any] = {"count": _MAX_PAGE_SIZE, **api_filters}
    owns_client = client is None
    api_client = client or httpx.Client(timeout=30.0)
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_cursors: set[str] = {start_cursor} if start_cursor else set()
    cursor: str | None = start_cursor

    try:
        for _page_number in range(max_pages):
            if cursor:
                sleeper(1.0)
            request_params = dict(params)
            if cursor:
                request_params["cursor"] = cursor

            response = _get_page(
                api_client,
                request_params,
                sleeper=sleeper,
            )
            if response.status_code >= 400:
                raise JobicyAPIError(
                    f"Jobicy respondeu HTTP {response.status_code}.",
                    status_code=response.status_code,
                    retry_after=response.headers.get("Retry-After"),
                )
            if "application/json" not in response.headers.get(
                "content-type", ""
            ).casefold():
                raise JobicyAPIError("Jobicy retornou conteúdo que não é JSON.")

            try:
                payload = response.json()
            except ValueError as exc:
                raise JobicyAPIError("Jobicy retornou JSON inválido.") from exc
            if not isinstance(payload, dict) or payload.get("success") is False:
                raise JobicyAPIError(
                    str(payload.get("error") if isinstance(payload, dict) else "")
                    or "A API Jobicy informou falha na consulta."
                )

            jobs = payload.get("jobs")
            if not isinstance(jobs, list):
                raise JobicyAPIError("A resposta Jobicy não contém uma lista de vagas.")

            for job in jobs:
                if not isinstance(job, dict):
                    raise JobicyAPIError(
                        "A API Jobicy retornou um registro de vaga inválido."
                    )
                normalized = _normalize_job(job)
                if normalized["external_id"] in seen_ids:
                    continue
                if search_tag and not search_query_matches(
                    search_tag,
                    normalized["title"],
                    normalized["company_name"],
                    normalized["description"],
                    normalized["technologies"],
                ):
                    continue
                seen_ids.add(normalized["external_id"])
                results.append(normalized)

            next_cursor = payload.get("nextCursor")
            if next_cursor is None:
                if payload.get("hasMore") is True:
                    raise JobicyAPIError(
                        "A API Jobicy informou mais resultados, mas não forneceu nextCursor."
                    )
                return results
            if not isinstance(next_cursor, str) or not next_cursor:
                raise JobicyAPIError("A API Jobicy retornou um cursor inválido.")
            if next_cursor in seen_cursors:
                raise JobicyAPIError("A API Jobicy repetiu um cursor de paginação.")
            seen_cursors.add(next_cursor)
            cursor = next_cursor

        if allow_partial:
            return JobicyPartialResults(results, next_cursor=cursor)
        raise JobicyPaginationLimitError(
            "Limite de páginas atingido; a coleta foi interrompida para evitar "
            "resultado parcial."
        )
    finally:
        if owns_client:
            api_client.close()
