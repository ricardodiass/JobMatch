"""Fail-closed source collection policy with fresh, exact robots and terms reviews."""

from datetime import UTC, datetime, timedelta

ALLOWED_ACCESS_METHODS = {"api", "rss", "xml", "html"}
DEFAULT_REVIEW_MAX_AGE_DAYS = 30

# Only sources with documented permission for periodic polling belong here.
SCHEDULED_COLLECTION_ALLOWLIST = frozenset({"Jobicy"})


class CollectionBlockedError(RuntimeError):
    """Raised when a source has not passed the collection compliance gate."""


def _as_datetime(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value


def _is_recent(value: datetime | str | None, current_time: datetime, max_age_days: int) -> bool:
    checked_at = _as_datetime(value)
    if checked_at is None:
        return False
    age = current_time - checked_at
    return timedelta(0) <= age <= timedelta(days=max_age_days)


def ensure_source_collection_allowed(
    source: dict,
    *,
    now: datetime | None = None,
    review_max_age_days: int = DEFAULT_REVIEW_MAX_AGE_DAYS,
    collection_scope: str = "manual",
) -> None:
    """Require a valid source review and enforce the requested collection scope."""
    name = str(source.get("name") or "Fonte sem nome")
    if collection_scope not in {"manual", "scheduled"}:
        raise ValueError("Escopo de coleta inválido.")
    if collection_scope == "scheduled" and name not in SCHEDULED_COLLECTION_ALLOWLIST:
        raise CollectionBlockedError(
            f"{name}: a documentação atual permite apenas buscas manuais; "
            "agendamento automático não autorizado."
        )
    if source.get("access_method") not in ALLOWED_ACCESS_METHODS:
        raise CollectionBlockedError(f"{name}: método de acesso não reconhecido.")
    if source.get("enabled") is not True:
        raise CollectionBlockedError(f"{name}: coleta desativada.")
    if source.get("compliance_status") != "approved":
        raise CollectionBlockedError(
            f"{name}: a documentação, os termos e o robots.txt ainda não foram aprovados."
        )

    for field in ("documentation_url", "terms_url", "robots_url"):
        if not source.get(field):
            raise CollectionBlockedError(f"{name}: falta registrar {field}.")

    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)

    compliance_checked_at = _as_datetime(source.get("last_compliance_check_at"))
    if compliance_checked_at is None:
        raise CollectionBlockedError(
            f"{name}: falta registrar a data da última verificação de conformidade."
        )
    if not _is_recent(compliance_checked_at, current_time, review_max_age_days):
        raise CollectionBlockedError(
            f"{name}: revisão de conformidade vencida ou com data futura."
        )
    if not source.get("robots_target_url"):
        raise CollectionBlockedError(f"{name}: falta registrar robots_target_url.")
    if source.get("robots_check_status") != "allowed":
        raise CollectionBlockedError(f"{name}: robots.txt não autorizou o endpoint configurado.")
    if source.get("robots_checked_path") != source.get("robots_target_url"):
        raise CollectionBlockedError(
            f"{name}: o caminho verificado no robots.txt difere do endpoint configurado."
        )
    if not _is_recent(source.get("robots_checked_at"), current_time, review_max_age_days):
        raise CollectionBlockedError(
            f"{name}: a verificação do robots.txt está ausente, vencida ou tem data futura."
        )
    if not _is_recent(source.get("terms_reviewed_at"), current_time, review_max_age_days):
        raise CollectionBlockedError(
            f"{name}: os Termos de Uso não foram revisados recentemente."
        )
