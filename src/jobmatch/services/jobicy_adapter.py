"""Compliant client for the public Jobicy remote-jobs API.

This adapter never enables a source. Callers must pass the persisted source
record through the fail-closed compliance policy before any network request.
"""

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.source_policy import ensure_source_collection_allowed

JOBICY_API_URL = "https://jobicy.com/api/jobs"
_ALLOWED_FILTERS = {"geo", "industry", "tag", "level", "type", "employer", "order"}
_MAX_PAGE_SIZE = 100
_MAX_PAGES = 10


class JobicyAPIError(RuntimeError):
    """Raised when Jobicy returns an invalid or unsuccessful API response."""

    def __init__(self, message: str, *, status_code: int | None = None,
                 retry_after: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class JobicyPaginationLimitError(JobicyAPIError):
    """Raised rather than silently returning an incomplete cursor traversal."""


def _validate_source(source: Mapping[str, Any]) -> None:
    ensure_source_collection_allowed(dict(source))
    configured_url = str(source.get("base_url") or "").rstrip("/")
    parsed = urlparse(configured_url)
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https", "jobicy.com", "/api/jobs"
    ):
        raise JobicyAPIError("A URL configurada para Jobicy não corresponde ao endpoint oficial.")
    if source.get("robots_target_url") != JOBICY_API_URL:
        raise JobicyAPIError("O endpoint aprovado no robots.txt não corresponde à API Jobicy.")


def _normalize_job(job: Mapping[str, Any]) -> dict[str, Any]:
    external_id = job.get("id")
    title = str(job.get("jobTitle") or "").strip()
    url = str(job.get("url") or "").strip()
    if external_id is None or not title or not url:
        raise JobicyAPIError("A API Jobicy retornou uma vaga sem ID, título ou URL.")

    geo = str(job.get("jobGeo") or "").strip()
    return {
        "external_id": str(external_id),
        "title": title,
        "company_name": str(job.get("companyName") or "Não informado").strip(),
        "job_url": url,
        # Public API links to the Jobicy listing, not necessarily the employer ATS.
        "application_url": None,
        "description": str(job.get("jobDescription") or job.get("jobExcerpt") or ""),
        "location_label": geo or None,
        "locations": [geo] if geo else [],
        "work_mode": "remote",
        "level": str(job.get("jobLevel") or "").strip() or None,
        "activities": job.get("jobIndustry") or [],
        "technologies": [],
        "published_at": job.get("pubDate"),
        "salary_min": job.get("salaryMin"),
        "salary_max": job.get("salaryMax"),
        "salary_currency": str(job.get("salaryCurrency") or "").strip() or None,
        # Feed membership alone is not proof that a listing remains open.
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": dict(job),
    }


def fetch_jobicy_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 5,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Fetch and normalize Jobicy listings after the source compliance gate.

    Cursor values are treated as opaque. Filters are kept identical across
    pages, requests are sequential, and pagination is bounded.
    """
    _validate_source(source)
    if not 1 <= max_pages <= _MAX_PAGES:
        raise ValueError(f"max_pages deve estar entre 1 e {_MAX_PAGES}.")

    query_filters = dict(filters or {})
    unknown_filters = set(query_filters) - _ALLOWED_FILTERS
    if unknown_filters:
        raise ValueError(f"Filtros Jobicy não reconhecidos: {', '.join(sorted(unknown_filters))}.")
    for key, value in query_filters.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"O filtro {key} precisa ser um texto não vazio.")

    params: dict[str, Any] = {"count": _MAX_PAGE_SIZE, **query_filters}
    owns_client = client is None
    api_client = client or httpx.Client(timeout=30.0)
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_cursors: set[str] = set()
    cursor: str | None = None

    try:
        for page_number in range(max_pages):
            request_params = dict(params)
            if cursor:
                request_params["cursor"] = cursor
            try:
                response = api_client.get(
                    JOBICY_API_URL,
                    params=request_params,
                    headers={
                        "Accept": "application/json",
                        "User-Agent": settings.user_agent,
                    },
                )
            except httpx.HTTPError as exc:
                raise JobicyAPIError(
                    f"Falha de comunicação com Jobicy: {exc.__class__.__name__}."
                ) from exc

            if response.status_code == 429:
                raise JobicyAPIError(
                    "Jobicy limitou a frequência de requisições; respeite Retry-After.",
                    status_code=429,
                    retry_after=response.headers.get("Retry-After"),
                )
            if response.status_code >= 400:
                raise JobicyAPIError(
                    f"Jobicy respondeu HTTP {response.status_code}.",
                    status_code=response.status_code,
                    retry_after=response.headers.get("Retry-After"),
                )
            if "application/json" not in response.headers.get("content-type", "").casefold():
                raise JobicyAPIError("Jobicy retornou conteúdo que não é JSON.")

            try:
                payload = response.json()
            except ValueError as exc:
                raise JobicyAPIError("Jobicy retornou JSON inválido.") from exc
            if not isinstance(payload, dict) or payload.get("success") is False:
                raise JobicyAPIError("A API Jobicy informou falha na consulta.")
            jobs = payload.get("jobs")
            if not isinstance(jobs, list):
                raise JobicyAPIError("A resposta Jobicy não contém uma lista de vagas.")

            for job in jobs:
                if not isinstance(job, dict):
                    raise JobicyAPIError("A API Jobicy retornou um registro de vaga inválido.")
                normalized = _normalize_job(job)
                if normalized["external_id"] not in seen_ids:
                    seen_ids.add(normalized["external_id"])
                    results.append(normalized)

            next_cursor = payload.get("nextCursor")
            if next_cursor is None:
                return results
            if not isinstance(next_cursor, str) or not next_cursor:
                raise JobicyAPIError("A API Jobicy retornou um cursor inválido.")
            if next_cursor in seen_cursors:
                raise JobicyAPIError("A API Jobicy repetiu um cursor de paginação.")
            seen_cursors.add(next_cursor)
            cursor = next_cursor

        raise JobicyPaginationLimitError(
            "Limite de páginas atingido; a coleta foi interrompida para evitar resultado parcial."
        )
    finally:
        if owns_client:
            api_client.close()
