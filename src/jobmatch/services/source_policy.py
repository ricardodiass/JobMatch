"""Fail-closed source collection policy with a recent compliance-review requirement."""

from datetime import UTC, datetime, timedelta

ALLOWED_ACCESS_METHODS = {"api", "rss", "html"}
DEFAULT_REVIEW_MAX_AGE_DAYS = 30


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


def ensure_source_collection_allowed(
    source: dict,
    *,
    now: datetime | None = None,
    review_max_age_days: int = DEFAULT_REVIEW_MAX_AGE_DAYS,
) -> None:
    """Require explicit enablement, approval, source references and a fresh review."""
    name = str(source.get("name") or "Fonte sem nome")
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

    checked_at = _as_datetime(source.get("last_compliance_check_at"))
    if checked_at is None:
        raise CollectionBlockedError(
            f"{name}: falta registrar a data da última verificação de conformidade."
        )

    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    age = current_time - checked_at
    if age < timedelta(0) or age > timedelta(days=review_max_age_days):
        raise CollectionBlockedError(
            f"{name}: revisão de conformidade vencida ou com data futura; "
            "verifique novamente antes de coletar."
        )
