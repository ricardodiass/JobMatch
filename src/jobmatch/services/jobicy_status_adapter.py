"""Client for Jobicy's public batch vacancy-status endpoint."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.source_policy import ensure_source_collection_allowed

JOBICY_API_URL = "https://jobicy.com/api/jobs"
JOBICY_STATUS_URL = "https://jobicy.com/api/jobs/status"
_MAX_IDS = 100
_MAX_RETRIES = 3
_VALID_STATUSES = {"active", "closed", "unknown"}


class JobicyStatusAPIError(RuntimeError):
    """Raised when the Jobicy batch status response is invalid or unsuccessful."""


@dataclass(frozen=True)
class JobicyStatusBatch:
    """Validated status response for one batch of Jobicy listing IDs."""

    checked_at: datetime
    statuses: dict[str, str]


def _policy_for_status(source: Mapping[str, object]) -> dict[str, object]:
    """Require the source and the exact status endpoint to pass fresh review."""
    base_policy = dict(source)
    ensure_source_collection_allowed(base_policy)

    status_policy = dict(base_policy)
    status_policy["robots_target_url"] = source.get("status_robots_target_url")
    status_policy["robots_check_status"] = source.get("status_robots_check_status")
    status_policy["robots_checked_at"] = source.get("status_robots_checked_at")
    status_policy["robots_checked_path"] = source.get("status_robots_checked_path")
    ensure_source_collection_allowed(status_policy)
    return status_policy


def _validate_source(source: Mapping[str, object]) -> None:
    _policy_for_status(source)
    base = urlparse(str(source.get("base_url") or ""))
    if (base.scheme, base.netloc, base.path, base.query, base.fragment) != (
        "https",
        "jobicy.com",
        "/api/jobs",
        "",
        "",
    ):
        raise JobicyStatusAPIError("A URL base da Jobicy não corresponde ao endpoint oficial.")
    target = str(source.get("status_robots_target_url") or "")
    if target != JOBICY_STATUS_URL:
        raise JobicyStatusAPIError("O endpoint de status não corresponde à URL oficial da Jobicy.")
    robots = urlparse(str(source.get("robots_url") or ""))
    if (
        (robots.scheme, robots.netloc, robots.path, robots.query, robots.fragment)
        != ("https", "jobicy.com", "/robots.txt", "", "")
    ):
        raise JobicyStatusAPIError(
            "A URL de robots.txt não corresponde à origem oficial da Jobicy."
        )


def _normalize_ids(ids: Sequence[str | int]) -> list[str]:
    if not 1 <= len(ids) <= _MAX_IDS:
        raise ValueError(f"Informe entre 1 e {_MAX_IDS} IDs por lote.")
    normalized: list[str] = []
    for raw_id in ids:
        if isinstance(raw_id, bool):
            raise ValueError("Os IDs Jobicy devem ser inteiros positivos.")
        value = str(raw_id)
        if not value.isascii() or not value.isdigit() or int(value) <= 0:
            raise ValueError("Os IDs Jobicy devem ser inteiros positivos.")
        normalized.append(str(int(value)))
    if len(set(normalized)) != len(normalized):
        raise ValueError("O lote não pode conter IDs repetidos.")
    return normalized


def _retry_delay(response: httpx.Response) -> float:
    value = response.headers.get("Retry-After", "1").strip()
    try:
        return max(1.0, float(value))
    except ValueError:
        return 1.0


def _parse_checked_at(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise JobicyStatusAPIError("A resposta Jobicy não contém checkedAt.")
    try:
        checked_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise JobicyStatusAPIError("A Jobicy retornou checkedAt inválido.") from exc
    if checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=UTC)
    return checked_at


def fetch_jobicy_statuses(
    source: Mapping[str, object],
    *,
    ids: Sequence[str | int],
    client: httpx.Client | None = None,
    sleeper: Callable[[float], None],
) -> JobicyStatusBatch:
    """Check 1–100 stored Jobicy IDs after both endpoint policies are approved."""
    _validate_source(source)
    normalized_ids = _normalize_ids(ids)
    owns_client = client is None
    api_client = client or httpx.Client(timeout=30.0)
    try:
        response: httpx.Response | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = api_client.get(
                    JOBICY_STATUS_URL,
                    params={"ids": ",".join(normalized_ids)},
                    headers={
                        "Accept": "application/json",
                        "User-Agent": settings.user_agent,
                    },
                )
            except httpx.HTTPError as exc:
                raise JobicyStatusAPIError(
                    f"Falha de comunicação com Jobicy: {exc.__class__.__name__}."
                ) from exc

            if response.status_code not in {429, 503}:
                break
            if attempt == _MAX_RETRIES - 1:
                raise JobicyStatusAPIError(
                    f"Jobicy recusou a verificação após {_MAX_RETRIES} tentativas "
                    f"(HTTP {response.status_code})."
                )
            sleeper(_retry_delay(response))

        if response is None:
            raise JobicyStatusAPIError("A Jobicy não retornou uma resposta.")
        if response.status_code >= 400:
            raise JobicyStatusAPIError(f"Jobicy respondeu HTTP {response.status_code}.")
        if "application/json" not in response.headers.get("content-type", "").casefold():
            raise JobicyStatusAPIError("Jobicy retornou conteúdo que não é JSON.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise JobicyStatusAPIError("Jobicy retornou JSON inválido.") from exc
        if not isinstance(payload, dict) or payload.get("success") is not True:
            detail = payload.get("error") if isinstance(payload, dict) else None
            raise JobicyStatusAPIError(str(detail or "A API Jobicy informou falha na consulta."))

        jobs = payload.get("jobs")
        count = payload.get("count")
        if (
            not isinstance(jobs, list)
            or isinstance(count, bool)
            or not isinstance(count, int)
            or count != len(normalized_ids)
        ):
            raise JobicyStatusAPIError("A resposta Jobicy não corresponde à quantidade de IDs.")
        if len(jobs) != len(normalized_ids):
            raise JobicyStatusAPIError("A resposta Jobicy está incompleta para o lote solicitado.")

        statuses: dict[str, str] = {}
        requested = set(normalized_ids)
        for item in jobs:
            if not isinstance(item, dict):
                raise JobicyStatusAPIError("A Jobicy retornou um status de vaga inválido.")
            raw_id = item.get("id")
            if isinstance(raw_id, bool) or not isinstance(raw_id, (int, str)):
                raise JobicyStatusAPIError("A Jobicy retornou um ID inválido.")
            job_id = str(raw_id)
            if not job_id.isascii() or not job_id.isdigit() or int(job_id) <= 0:
                raise JobicyStatusAPIError("A Jobicy retornou um ID inválido.")
            job_id = str(int(job_id))
            status = item.get("status")
            if job_id not in requested or job_id in statuses:
                raise JobicyStatusAPIError("A resposta Jobicy contém IDs inesperados ou repetidos.")
            if not isinstance(status, str) or status not in _VALID_STATUSES:
                raise JobicyStatusAPIError(
                    "A Jobicy retornou um estado de disponibilidade inválido."
                )
            statuses[job_id] = status

        if set(statuses) != requested:
            raise JobicyStatusAPIError("A resposta Jobicy não contém todos os IDs solicitados.")

        return JobicyStatusBatch(
            checked_at=_parse_checked_at(payload.get("checkedAt")),
            statuses=statuses,
        )
    finally:
        if owns_client:
            api_client.close()
