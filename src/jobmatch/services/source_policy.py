"""Fail-closed source collection policy."""

ALLOWED_ACCESS_METHODS = {"api", "rss", "html"}


class CollectionBlockedError(RuntimeError):
    """Raised when a source has not passed the collection compliance gate."""


def ensure_source_collection_allowed(source: dict) -> None:
    """Require explicit enablement and an approved compliance review."""
    name = str(source.get("name") or "Fonte sem nome")
    if source.get("access_method") not in ALLOWED_ACCESS_METHODS:
        raise CollectionBlockedError(f"{name}: método de acesso não reconhecido.")
    if source.get("enabled") is not True:
        raise CollectionBlockedError(f"{name}: coleta desativada.")
    if source.get("compliance_status") != "approved":
        raise CollectionBlockedError(
            f"{name}: a documentação, os termos e o robots.txt ainda não foram aprovados."
        )
    if not source.get("last_compliance_check_at"):
        raise CollectionBlockedError(
            f"{name}: falta registrar a data da última verificação de conformidade."
        )
