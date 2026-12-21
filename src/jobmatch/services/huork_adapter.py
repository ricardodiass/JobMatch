"""Compliant client for Huork's public Brazilian jobs JSON API."""

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.profile_builder import SKILL_PATTERNS
from jobmatch.services.search_query import search_query_matches
from jobmatch.services.source_policy import ensure_source_collection_allowed

HUORK_API_URL = "https://www.huork.com/api/jobs/"
_MAX_PAGES = 3
_PAGE_SIZE = 50
_MAX_RESPONSE_BYTES = 5 * 1024 * 1024
_DESCRIPTION_LIMIT = 1800
_ALLOWED_LEVELS = {
    "entry-level": ("estágio", "estagio", "aprendiz", "trainee", "entry level"),
    "junior": ("júnior", "junior", "jr."),
    "midweight": ("pleno", "mid-level", "mid level"),
    "senior": ("sênior", "senior", "sr."),
    "director": ("diretor", "diretora", "director", "head of"),
}
_CONTRACT_TYPES = {
    "internship": ("estágio", "estagio", "aprendiz", "trainee", "intern"),
    "full-time": ("tempo integral", "full-time", "full time", "clt"),
    "part-time": ("meio período", "meio periodo", "part-time", "part time"),
    "contract": ("pj", "freelance", "temporário", "temporario", "contrato"),
}


class HuorkAPIError(RuntimeError):
    """Raised when Huork returns an invalid or unsuccessful API response."""


class HuorkPartialResults(list[dict[str, Any]]):
    """A bounded page set that must not be used as a complete absence snapshot."""

    is_partial = True


class _DescriptionParser(HTMLParser):
    """Convert public HTML descriptions to plain text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() in {"script", "style"}:
            self.ignored += 1
        elif not self.ignored and tag.casefold() in {
            "p", "br", "li", "div", "h1", "h2", "h3",
        }:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style"} and self.ignored:
            self.ignored -= 1
        elif not self.ignored and tag.casefold() in {
            "p", "br", "li", "div", "h1", "h2", "h3",
        }:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.ignored and data.strip():
            self.parts.append(data.strip())


def _plain_text(value: str) -> str:
    parser = _DescriptionParser()
    parser.feed(value)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def _extract_technologies(value: str) -> list[str]:
    return sorted(
        skill
        for skill, patterns in SKILL_PATTERNS.items()
        if any(re.search(pattern, value, re.IGNORECASE) for pattern in patterns)
    )


def _has_term(value: str, terms: tuple[str, ...]) -> bool:
    normalized = value.casefold()
    return any(term in normalized for term in terms)


def _published_at(value: Any) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace(" ", "T"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat()


def _safe_money(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value >= 0 else None


def _official_job_url(value: Any) -> str:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    try:
        valid_port = parsed.port is None
    except ValueError:
        valid_port = False
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"huork.com", "www.huork.com"}
        or not valid_port
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.startswith(("/br/job/", "/pt/job/"))
    ):
        raise HuorkAPIError("Huork retornou um anúncio sem link HTTPS oficial válido.")
    return raw


def _normalize_job(job: Mapping[str, Any], *, now: datetime) -> dict[str, Any] | None:
    external_id = job.get("id")
    title = str(job.get("title") or "").strip()
    if external_id is None or not title:
        return None

    job_url = _official_job_url(job.get("url"))
    company = str(job.get("company") or "Não informado").strip() or "Não informado"
    city = str(job.get("city") or "").strip()
    region = str(job.get("region_code") or job.get("region") or "").strip()
    country = str(job.get("country") or "BR").strip().upper()
    location_parts = [part for part in (city, region) if part]
    if country in {"BR", "BRA", "BRASIL"}:
        location_parts.append("Brasil")
    location_label = " - ".join(location_parts) or "Brasil"
    workplace = str(job.get("workplace") or "").strip().casefold()
    work_mode = {
        "remote": "remoto",
        "hybrid": "hibrido",
        "onsite": "presencial",
    }.get(workplace)
    description_parts = [
        str(job.get(key) or "").strip()
        for key in ("description", "requirements", "benefits")
        if str(job.get(key) or "").strip()
    ]
    description = _plain_text(" ".join(description_parts))[:_DESCRIPTION_LIMIT]
    category = str(job.get("category") or "").strip()
    contract = str(job.get("contract") or "").strip()
    searchable = " ".join((title, company, description, category, contract))
    level = next(
        (name for name, terms in _ALLOWED_LEVELS.items() if _has_term(searchable, terms)),
        None,
    )
    contract_type = next(
        (
            name
            for name, terms in _CONTRACT_TYPES.items()
            if _has_term(contract.casefold(), terms)
        ),
        None,
    )

    expires_at = _published_at(job.get("expires_at"))
    if expires_at:
        try:
            if datetime.fromisoformat(expires_at) <= now:
                return None
        except ValueError:
            pass

    salary_currency = str(job.get("currency") or "").strip().upper() or None
    return {
        "external_id": str(external_id)[:180],
        "title": title,
        "company_name": company,
        "description": description,
        "job_url": job_url,
        "application_url": job_url,
        "location_label": location_label,
        "locations": [*location_parts],
        "work_mode": work_mode,
        "level": level,
        "technologies": _extract_technologies(searchable),
        "activities": [value for value in (category, contract) if value],
        "education_requirements": [],
        "salary_min": _safe_money(job.get("salary_min")),
        "salary_max": _safe_money(job.get("salary_max")),
        "salary_currency": salary_currency,
        "published_at": _published_at(job.get("published_at")),
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": {
            "country": country,
            "region": region,
            "city": city,
            "category": category,
            "contract": contract,
            "workplace": workplace,
            "salary_period": str(job.get("salary_period") or ""),
            "expires_at": expires_at,
            "pcd": bool(job.get("pcd", False)),
            "source_url": job_url,
        },
    }


def _validate_source(source: Mapping[str, Any]) -> None:
    ensure_source_collection_allowed(dict(source))
    parsed = urlparse(str(source.get("base_url") or "").rstrip("/"))
    if (parsed.scheme, parsed.netloc, parsed.path) != ("https", "www.huork.com", ""):
        raise HuorkAPIError("A URL configurada para Huork não corresponde à origem oficial.")
    if source.get("robots_target_url") != HUORK_API_URL:
        raise HuorkAPIError("O endpoint aprovado no robots.txt não corresponde à API Huork.")


def _read_page(response: httpx.Response) -> dict[str, Any]:
    if response.history or 300 <= response.status_code < 400:
        raise HuorkAPIError("Huork redirecionou a API; a consulta foi interrompida.")
    if response.status_code >= 400:
        retry = response.headers.get("Retry-After")
        suffix = f" Tente novamente após {retry}s." if retry else ""
        raise HuorkAPIError(f"Huork respondeu HTTP {response.status_code}.{suffix}")
    content_type = response.headers.get("content-type", "").casefold()
    if "application/json" not in content_type:
        raise HuorkAPIError("Huork retornou conteúdo que não é JSON.")
    if len(response.content) > _MAX_RESPONSE_BYTES:
        raise HuorkAPIError("A resposta da API Huork excedeu o limite de 5 MiB.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise HuorkAPIError("Huork retornou JSON inválido.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise HuorkAPIError("Huork retornou uma estrutura JSON inesperada.")
    return payload


def fetch_huork_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 3,
    client: httpx.Client | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Fetch a bounded number of pages from the documented Brazil jobs API."""
    _validate_source(source)
    if not 1 <= max_pages <= _MAX_PAGES:
        raise ValueError(f"max_pages deve estar entre 1 e {_MAX_PAGES}.")
    query_filters = dict(filters or {})
    unknown = set(query_filters) - {"tag", "level", "type"}
    if unknown:
        raise ValueError(f"Filtros Huork não reconhecidos: {', '.join(sorted(unknown))}.")
    tag = str(query_filters.get("tag") or "").strip()
    level = str(query_filters.get("level") or "").strip()
    job_type = str(query_filters.get("type") or "").strip()
    if tag and len(tag) > 128:
        raise ValueError("A palavra-chave para Huork deve ter no máximo 128 caracteres.")
    if level and level not in _ALLOWED_LEVELS:
        raise ValueError("O nível profissional selecionado não é válido.")
    if job_type and job_type not in _CONTRACT_TYPES:
        raise ValueError("O tipo de contratação selecionado não é válido.")

    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    request_tag = (
        tag
        if tag and "," not in tag and ";" not in tag and " ou " not in tag.casefold()
        else ""
    )
    owns_client = client is None
    api_client = client or httpx.Client(timeout=25.0, follow_redirects=False)
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    total_pages = 1
    try:
        for page in range(1, max_pages + 1):
            try:
                response = api_client.get(
                    HUORK_API_URL,
                    params={
                        "country": "BR",
                        "limit": _PAGE_SIZE,
                        "page": page,
                        **({"q": request_tag} if request_tag else {}),
                    },
                    headers={
                        "Accept": "application/json",
                        "User-Agent": settings.user_agent,
                    },
                )
            except httpx.HTTPError as exc:
                raise HuorkAPIError(
                    f"Falha de comunicação com Huork: {exc.__class__.__name__}."
                ) from exc
            payload = _read_page(response)
            total_pages = int(payload.get("pages") or 1)
            for item in payload["jobs"]:
                if not isinstance(item, dict):
                    continue
                vacancy = _normalize_job(item, now=current_time)
                if vacancy is None:
                    continue
                external_id = vacancy["external_id"]
                if external_id in seen_ids:
                    continue
                searchable = " ".join(
                    (
                        vacancy["title"],
                        vacancy["company_name"],
                        vacancy["description"],
                        " ".join(vacancy["activities"]),
                    )
                )
                if tag and not search_query_matches(
                    tag, searchable, vacancy["technologies"]
                ):
                    continue
                if level and not _has_term(searchable, _ALLOWED_LEVELS[level]):
                    continue
                if job_type and job_type not in {
                    key
                    for key, terms in _CONTRACT_TYPES.items()
                    if _has_term(" ".join(vacancy["activities"]).casefold(), terms)
                }:
                    continue
                seen_ids.add(external_id)
                results.append(vacancy)
            if page >= total_pages or not payload["jobs"]:
                return results
        if total_pages > max_pages:
            return HuorkPartialResults(results)
        return results
    finally:
        if owns_client:
            api_client.close()
