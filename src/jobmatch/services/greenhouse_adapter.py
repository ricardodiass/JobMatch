"""Compliant client for public Greenhouse Job Board APIs."""

import re
from collections.abc import Mapping
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.profile_builder import SKILL_PATTERNS
from jobmatch.services.source_policy import ensure_source_collection_allowed

_MAX_BOARDS = 10
_LEVEL_TERMS = {
    "entry-level": ("entry level", "entry-level", "estágio", "intern"),
    "junior": ("junior", "júnior", "jr."),
    "midweight": ("mid-level", "mid level", "pleno"),
    "senior": ("senior", "sênior", "sr."),
    "director": ("director", "diretor", "head of"),
}
_TYPE_TERMS = {
    "internship": ("intern", "estágio", "estagio"),
    "full-time": ("full-time", "full time", "tempo integral"),
    "part-time": ("part-time", "part time", "meio período"),
    "contract": ("contract", "contractor", "contrato", "freelance", "pj"),
}


class GreenhouseAPIError(RuntimeError):
    """Raised when a configured public Greenhouse board cannot be read."""


class _TextParser(HTMLParser):
    """Extract readable text while ignoring scripts and styles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() in {"script", "style"}:
            self.ignored += 1
        elif not self.ignored:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style"} and self.ignored:
            self.ignored -= 1

    def handle_data(self, data: str) -> None:
        if not self.ignored and data.strip():
            self.parts.append(data.strip())


def _plain_text(value: str) -> str:
    parser = _TextParser()
    parser.feed(value)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def _extract_technologies(description: str) -> list[str]:
    return sorted(
        skill
        for skill, patterns in SKILL_PATTERNS.items()
        if any(re.search(pattern, description, re.IGNORECASE) for pattern in patterns)
    )


def _find_terms(text: str, terms: tuple[str, ...]) -> bool:
    normalized = text.casefold()
    return any(term in normalized for term in terms)


def _validate_source(source: Mapping[str, Any]) -> str:
    ensure_source_collection_allowed(dict(source))
    base_url = str(source.get("base_url") or "").rstrip("/")
    parsed = urlparse(base_url)
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https",
        "boards-api.greenhouse.io",
        "/v1",
    ):
        raise GreenhouseAPIError(
            "A URL configurada para Greenhouse não é o endpoint oficial."
        )
    expected_target = f"{base_url}/boards/example/jobs"
    if source.get("robots_target_url") != expected_target:
        raise GreenhouseAPIError(
            "O endpoint aprovado no robots.txt não corresponde à API pública de vagas."
        )

    tokens = [
        token.strip()
        for token in settings.greenhouse_board_tokens.split(",")
        if token.strip()
    ]
    if not tokens:
        raise GreenhouseAPIError(
            "Configure GREENHOUSE_BOARD_TOKENS com os identificadores dos quadros "
            "de empresas separados por vírgula."
        )
    if len(tokens) > _MAX_BOARDS or any(
        not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", token) for token in tokens
    ):
        raise GreenhouseAPIError(
            f"Informe até {_MAX_BOARDS} identificadores Greenhouse válidos."
        )
    return ",".join(tokens)


def _normalize_job(
    job: Mapping[str, Any],
    *,
    board_token: str,
    company_name: str,
) -> dict[str, Any]:
    job_id = job.get("id")
    title = str(job.get("title") or "").strip()
    raw_url = str(job.get("absolute_url") or "").strip()
    parsed = urlparse(raw_url)
    if job_id is None or not title or parsed.scheme != "https" or not parsed.hostname:
        raise GreenhouseAPIError(
            "O quadro Greenhouse retornou uma vaga sem ID, título ou URL HTTPS válido."
        )

    content = _plain_text(str(job.get("content") or ""))
    location = job.get("location") if isinstance(job.get("location"), dict) else {}
    location_label = str(location.get("name") or "").strip()
    searchable_text = f"{title} {content} {location_label}"
    offices = job.get("offices") if isinstance(job.get("offices"), list) else []
    locations = [
        str(office.get("name")).strip()
        for office in offices
        if isinstance(office, dict) and office.get("name")
    ]
    if location_label and location_label not in locations:
        locations.insert(0, location_label)

    remote = _find_terms(searchable_text, ("remote", "remoto", "work from home", "home office"))
    hybrid = _find_terms(searchable_text, ("hybrid", "híbrido", "hibrido"))
    onsite = _find_terms(searchable_text, ("on-site", "onsite", "presencial"))
    work_mode = "remoto" if remote else "hibrido" if hybrid else "presencial" if onsite else None

    departments = job.get("departments") if isinstance(job.get("departments"), list) else []
    activities = [
        str(department.get("name")).strip()
        for department in departments
        if isinstance(department, dict) and department.get("name")
    ]

    return {
        "external_id": f"{board_token}:{job_id}",
        "title": title,
        "company_name": company_name or "Não informado",
        "description": content,
        "job_url": raw_url,
        "application_url": raw_url,
        "location_label": location_label or None,
        "locations": locations,
        "work_mode": work_mode,
        "level": next(
            (level for level, terms in _LEVEL_TERMS.items() if _find_terms(searchable_text, terms)),
            None,
        ),
        "technologies": _extract_technologies(content),
        "activities": activities,
        "education_requirements": [],
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
        # Greenhouse exposes updated_at; it is not treated as a publication date.
        "published_at": None,
        "source_updated_at": job.get("updated_at"),
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": {**dict(job), "board_token": board_token},
    }


def fetch_greenhouse_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 3,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Fetch public vacancies from up to ten explicitly configured company boards."""
    if not 1 <= max_pages <= _MAX_BOARDS:
        raise ValueError(f"max_pages deve estar entre 1 e {_MAX_BOARDS}.")
    token_list = _validate_source(source).split(",")
    query_filters = dict(filters or {})
    unknown = set(query_filters) - {"tag", "level", "type"}
    if unknown:
        raise ValueError(f"Filtros Greenhouse não reconhecidos: {', '.join(sorted(unknown))}.")
    tag = str(query_filters.get("tag") or "").strip().casefold()
    level = str(query_filters.get("level") or "").strip()
    job_type = str(query_filters.get("type") or "").strip()
    if level and level not in _LEVEL_TERMS:
        raise ValueError("O nível selecionado não é válido para Greenhouse.")
    if job_type and job_type not in _TYPE_TERMS:
        raise ValueError("O tipo de contratação selecionado não é válido para Greenhouse.")

    owns_client = client is None
    api_client = client or httpx.Client(timeout=25.0)
    base_url = str(source["base_url"]).rstrip("/")
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    try:
        for token in token_list[:max_pages]:
            try:
                board_response = api_client.get(
                    f"{base_url}/boards/{token}",
                    headers={"Accept": "application/json", "User-Agent": settings.user_agent},
                )
                if board_response.status_code >= 400:
                    raise GreenhouseAPIError(
                        f"Greenhouse não conseguiu consultar o quadro {token} "
                        f"(HTTP {board_response.status_code})."
                    )
                board_data = board_response.json()
                company_name = (
                    str(board_data.get("name") or token)
                    if isinstance(board_data, dict)
                    else token
                )

                jobs_response = api_client.get(
                    f"{base_url}/boards/{token}/jobs",
                    params={"content": "true"},
                    headers={"Accept": "application/json", "User-Agent": settings.user_agent},
                )
            except httpx.HTTPError as exc:
                raise GreenhouseAPIError(
                    f"Falha de comunicação com Greenhouse: {exc.__class__.__name__}."
                ) from exc
            if jobs_response.status_code >= 400:
                raise GreenhouseAPIError(
                    f"Greenhouse não conseguiu listar vagas do quadro {token} "
                    f"(HTTP {jobs_response.status_code})."
                )
            try:
                payload = jobs_response.json()
            except ValueError as exc:
                raise GreenhouseAPIError("Greenhouse retornou JSON inválido.") from exc
            jobs = payload.get("jobs") if isinstance(payload, dict) else None
            if not isinstance(jobs, list):
                raise GreenhouseAPIError(
                    f"O quadro Greenhouse {token} não retornou uma lista de vagas."
                )

            for job in jobs:
                if not isinstance(job, dict):
                    raise GreenhouseAPIError("Greenhouse retornou um registro inválido.")
                normalized = _normalize_job(
                    job,
                    board_token=token,
                    company_name=company_name,
                )
                haystack = (
                    f"{normalized['title']} {normalized['description']} "
                    f"{normalized['company_name']}"
                ).casefold()
                if tag and tag not in haystack:
                    continue
                if level and not _find_terms(haystack, _LEVEL_TERMS[level]):
                    continue
                if job_type and not _find_terms(haystack, _TYPE_TERMS[job_type]):
                    continue
                if normalized["external_id"] not in seen_ids:
                    seen_ids.add(normalized["external_id"])
                    results.append(normalized)
    finally:
        if owns_client:
            api_client.close()

    return results
