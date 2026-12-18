"""Compliant client for the official Empregando Brasil XML vacancy feed."""

import re
import unicodedata
import xml.etree.ElementTree as ET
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

EMPREGANDO_BRASIL_FEED_URL = (
    "https://empregandobrasil.com.br/feeds/partners/jobs.xml"
)
_DESCRIPTION_LIMIT = 500
_MAX_RESPONSE_BYTES = 128 * 1024 * 1024
_STREAM_CHUNK_BYTES = 64 * 1024
_ALLOWED_FILTERS = {"tag", "level", "type"}
_LEVEL_TERMS = {
    "entry-level": ("estágio", "estagio", "aprendiz", "trainee", "entry level"),
    "junior": ("júnior", "junior", "jr."),
    "midweight": ("pleno", "mid-level", "mid level"),
    "senior": ("sênior", "senior", "sr."),
    "director": ("diretor", "diretora", "director", "head of"),
}
_TYPE_TERMS = {
    "internship": ("estágio", "estagio", "aprendiz", "trainee", "intern"),
    "full-time": ("clt", "tempo integral", "full-time", "full time"),
    "part-time": ("meio período", "meio periodo", "part-time", "part time"),
    "contract": ("pj", "freelancer", "temporário", "temporario", "contrato"),
}


class EmpregandoBrasilFeedError(RuntimeError):
    """Raised when Empregando Brasil returns an invalid or unsuccessful feed."""


class _DescriptionParser(HTMLParser):
    """Extract readable text while excluding scripts and styles."""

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


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def _child_text(item: ET.Element, name: str) -> str:
    for child in item:
        if child.tag.rsplit("}", 1)[-1].casefold() == name.casefold():
            return (child.text or "").strip()
    return ""


def _official_job_url(value: Any) -> str:
    raw_url = str(value or "").strip()
    parsed = urlparse(raw_url)
    try:
        valid_port = parsed.port is None
    except ValueError:
        valid_port = False
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not valid_port
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise EmpregandoBrasilFeedError(
            "O feed do Empregando Brasil retornou um anúncio sem link HTTPS válido."
        )
    return raw_url


def _published_at(value: str) -> str | None:
    if not value:
        return None
    raw_value = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_value):
            parsed = datetime.strptime(raw_value, "%Y-%m-%d").replace(tzinfo=UTC)
        else:
            parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat()


def _extract_technologies(text: str) -> list[str]:
    found = {
        skill
        for skill, patterns in SKILL_PATTERNS.items()
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
    }
    return sorted(found)


def _matches_filter(text: str, value: str, terms: tuple[str, ...]) -> bool:
    normalized_text = _fold(text)
    normalized_value = _fold(value)
    return bool(normalized_value) and any(
        _fold(term) in normalized_text for term in terms
    )


def _normalize_job(item: ET.Element) -> dict[str, Any] | None:
    external_id = (
        _child_text(item, "id")
        or _child_text(item, "referencenumber")
        or _child_text(item, "slug")
    )
    title = _child_text(item, "title")
    job_url = _official_job_url(_child_text(item, "url"))
    if not external_id or not title:
        return None

    company_name = _child_text(item, "company") or "Não informado"
    city = _child_text(item, "city")
    state = _child_text(item, "state").upper()
    country = _child_text(item, "country").upper()
    description_html = _child_text(item, "description")
    description = _plain_text(description_html)[:_DESCRIPTION_LIMIT]
    published_at = _published_at(
        _child_text(item, "published") or _child_text(item, "created")
    )
    raw_work_mode = _fold(_child_text(item, "workmode"))
    work_mode_text = _fold(" ".join((title, description)))
    if raw_work_mode in {"remoto", "remote", "home office"} or (
        not raw_work_mode
        and any(term in work_mode_text for term in ("remoto", "remote", "home office"))
    ):
        work_mode = "remoto"
    elif raw_work_mode in {"hibrido", "hybrid"} or (
        not raw_work_mode and any(term in work_mode_text for term in ("hibrido", "hybrid"))
    ):
        work_mode = "híbrido"
    elif raw_work_mode in {"presencial", "onsite", "on-site"} or (
        not raw_work_mode
        and any(term in work_mode_text for term in ("presencial", "onsite", "on-site"))
    ):
        work_mode = "presencial"
    else:
        work_mode = None

    locations = [value for value in (city, state) if value]
    if country in {"BR", "BRA", "BRASIL"} or not country:
        locations.append("Brasil")
    location_label = " - ".join((city, state)) if city and state else (
        city or state or "Brasil"
    )
    if "Brasil" not in location_label and (country in {"BR", "BRA", "BRASIL"} or not country):
        location_label = f"{location_label}, Brasil"

    searchable_text = " ".join((title, company_name, description, location_label))
    normalized_text = _fold(searchable_text)
    level = next(
        (
            name
            for name, terms in _LEVEL_TERMS.items()
            if any(_fold(term) in normalized_text for term in terms)
        ),
        None,
    )
    raw_job_type = _fold(_child_text(item, "jobtype"))
    contract_type = next(
        (
            name
            for name, terms in _TYPE_TERMS.items()
            if raw_job_type
            and any(_fold(term) == raw_job_type or _fold(term) in raw_job_type for term in terms)
        ),
        None,
    )
    if contract_type is None:
        contract_type = next(
            (
                name
                for name, terms in _TYPE_TERMS.items()
                if any(_fold(term) in normalized_text for term in terms)
            ),
            None,
        )
    activities = [contract_type] if contract_type else []

    return {
        "external_id": str(external_id),
        "title": title,
        "company_name": company_name,
        "description": description,
        "job_url": job_url,
        "application_url": job_url,
        "location_label": location_label,
        "locations": list(dict.fromkeys(locations)),
        "work_mode": work_mode,
        "level": level,
        "technologies": _extract_technologies(searchable_text),
        "activities": activities,
        "education_requirements": [],
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
        "published_at": published_at,
        "availability_status": "unknown",
        "raw_payload": {
            "city": city,
            "state": state,
            "country": country or "BR",
            "published": _child_text(item, "published"),
            "created": _child_text(item, "created"),
            "job_type": _child_text(item, "jobtype"),
            "work_mode": _child_text(item, "workmode"),
        },
        "_search_text": searchable_text,
        "_contract_type": contract_type,
    }


def _validate_source(source: Mapping[str, Any]) -> None:
    ensure_source_collection_allowed(dict(source))
    parsed = urlparse(str(source.get("base_url") or ""))
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https",
        "empregandobrasil.com.br",
        "",
    ):
        raise EmpregandoBrasilFeedError(
            "A URL configurada para Empregando Brasil não é a origem oficial."
        )
    if source.get("robots_target_url") != EMPREGANDO_BRASIL_FEED_URL:
        raise EmpregandoBrasilFeedError(
            "O endpoint aprovado no robots.txt não corresponde ao feed XML oficial."
        )


def fetch_empregando_brasil_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 1,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Stream one reviewed XML feed and retain only locally matching vacancies."""
    _validate_source(source)
    if max_pages != 1:
        raise ValueError("O feed do Empregando Brasil aceita apenas uma consulta por busca.")
    clean_filters = dict(filters or {})
    unknown_filters = set(clean_filters) - _ALLOWED_FILTERS
    if unknown_filters:
        raise ValueError("Filtros Empregando Brasil inválidos.")
    for key, value in clean_filters.items():
        if not isinstance(value, str) or len(value) > 140:
            raise ValueError(f"Filtro {key} inválido.")

    tag = clean_filters.get("tag", "").strip()
    level = clean_filters.get("level", "").strip()
    job_type = clean_filters.get("type", "").strip()
    parser = ET.XMLPullParser(events=("start", "end"))
    stack: list[ET.Element] = []
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    root_name: str | None = None
    bytes_received = 0
    marker_tail = b""

    def consume_parser_events() -> None:
        nonlocal root_name

        for event, element in parser.read_events():
            local_name = element.tag.rsplit("}", 1)[-1].casefold()
            if event == "start":
                if not stack:
                    root_name = local_name
                stack.append(element)
                continue

            inside_job = any(
                ancestor.tag.rsplit("}", 1)[-1].casefold() == "job"
                for ancestor in stack
            )
            if local_name == "job":
                vacancy = _normalize_job(element)
                if vacancy is not None:
                    external_id = vacancy["external_id"]
                    if external_id not in seen_ids:
                        searchable_text = str(vacancy.pop("_search_text"))
                        contract_type = vacancy.pop("_contract_type")
                        matches_tag = not tag or search_query_matches(
                            tag,
                            searchable_text,
                            vacancy.get("technologies") or [],
                        )
                        matches_level = not level or _matches_filter(
                            searchable_text,
                            level,
                            _LEVEL_TERMS.get(level, ()),
                        )
                        matches_type = not job_type or contract_type == job_type
                        if matches_tag and matches_level and matches_type:
                            seen_ids.add(external_id)
                            normalized.append(vacancy)
                if len(stack) > 1:
                    stack[-2].remove(element)
                element.clear()
            elif not inside_job and len(stack) > 1:
                # Drop completed feed metadata outside a vacancy to keep memory bounded.
                stack[-2].remove(element)
                element.clear()

            if stack:
                stack.pop()

    owns_client = client is None
    feed_client = client or httpx.Client(timeout=60.0, follow_redirects=False)
    try:
        try:
            with feed_client.stream(
                "GET",
                EMPREGANDO_BRASIL_FEED_URL,
                headers={
                    "User-Agent": settings.user_agent,
                    "Accept": "application/xml, text/xml;q=0.9",
                },
            ) as response:
                if response.history or 300 <= response.status_code < 400:
                    raise EmpregandoBrasilFeedError(
                        "O Empregando Brasil redirecionou o feed; a consulta foi interrompida."
                    )
                if not 200 <= response.status_code < 300:
                    raise EmpregandoBrasilFeedError(
                        f"Empregando Brasil respondeu HTTP {response.status_code}."
                    )

                content_type = response.headers.get("content-type", "").casefold()
                if not any(value in content_type for value in ("xml", "rss")):
                    raise EmpregandoBrasilFeedError(
                        "O endpoint do Empregando Brasil não retornou conteúdo XML."
                    )

                content_length = response.headers.get("content-length", "").strip()
                if content_length.isdigit() and int(content_length) > _MAX_RESPONSE_BYTES:
                    raise EmpregandoBrasilFeedError(
                        "O feed do Empregando Brasil excedeu o limite de 128 MiB."
                    )

                for chunk in response.iter_bytes(chunk_size=_STREAM_CHUNK_BYTES):
                    bytes_received += len(chunk)
                    if bytes_received > _MAX_RESPONSE_BYTES:
                        raise EmpregandoBrasilFeedError(
                            "O feed do Empregando Brasil excedeu o limite de 128 MiB."
                        )

                    marker_probe = marker_tail + chunk.upper()
                    if b"<!DOCTYPE" in marker_probe or b"<!ENTITY" in marker_probe:
                        raise EmpregandoBrasilFeedError(
                            "O feed XML contém declarações DTD/ENTITY não permitidas."
                        )
                    marker_tail = marker_probe[-16:]

                    parser.feed(chunk)
                    consume_parser_events()

                parser.close()
                consume_parser_events()
        except httpx.HTTPError as exc:
            raise EmpregandoBrasilFeedError(
                "Falha de comunicação com Empregando Brasil: "
                f"{exc.__class__.__name__}."
            ) from exc
        except ET.ParseError as exc:
            raise EmpregandoBrasilFeedError(
                "O feed XML do Empregando Brasil está inválido."
            ) from exc

        if root_name not in {"jobs", "source"}:
            raise EmpregandoBrasilFeedError(
                "A resposta do Empregando Brasil não contém uma raiz XML de vagas válida."
            )

        return normalized
    finally:
        if owns_client:
            feed_client.close()
