"""Presentation-only formatters for text received from job sources."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from html import unescape
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_CURRENCY_PREFIXES = {
    "BRL": "R$", "USD": "USD", "EUR": "EUR", "GBP": "GBP", "CAD": "CAD", "AUD": "AUD",
}
_LEVELS = {
    "estagio": (0, "Estágio"), "intern": (0, "Estágio"), "internship": (0, "Estágio"),
    "trainee": (0, "Estágio"), "entry level": (1, "Júnior"), "entry-level": (1, "Júnior"),
    "junior": (1, "Júnior"), "jr": (1, "Júnior"), "mid": (2, "Pleno"),
    "midweight": (2, "Pleno"), "mid level": (2, "Pleno"), "mid-level": (2, "Pleno"),
    "pleno": (2, "Pleno"), "senior": (3, "Sênior"), "sr": (3, "Sênior"),
    "lead": (4, "Líder"), "tech lead": (4, "Líder"), "lider": (4, "Líder"),
    "director": (5, "Direção"), "diretor": (5, "Direção"), "diretora": (5, "Direção"),
}
_MODE_ALIASES = {
    "remote": "Remoto", "remoto": "Remoto", "hybrid": "Híbrido", "hibrido": "Híbrido",
    "on-site": "Presencial", "on site": "Presencial", "onsite": "Presencial",
    "presencial": "Presencial", "anywhere": "Qualquer lugar", "qualquer lugar": "Qualquer lugar",
}


def decode_entities(value: Any) -> str:
    """Decode HTML entities once; return plain text so Jinja can autoescape it."""
    return "" if value is None else unescape(str(value))


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _amount(value: Decimal) -> str:
    rounded = (
        value.quantize(Decimal("1"))
        if value == value.to_integral_value()
        else value.quantize(Decimal("0.01"))
    )
    whole, separator, fraction = format(abs(rounded), "f").partition(".")
    formatted = f"{int(whole):,}".replace(",", ".")
    if separator and fraction.strip("0"):
        formatted += "," + fraction.rstrip("0")
    return ("-" if rounded < 0 else "") + formatted


def format_number(value: Any) -> str:
    """Format integer-like dashboard quantities with Brazilian grouping."""
    return _amount(_decimal(value) or Decimal("0"))


def format_salary(minimum: Any, maximum: Any = None, currency: str | None = None) -> str:
    """Format the source currency without inventing an exchange-rate estimate."""
    low = _decimal(minimum)
    high = _decimal(maximum)
    low = low if low is not None and low > 0 else None
    high = high if high is not None and high > 0 else None
    if low is None and high is None:
        return ""
    code = (currency or "BRL").strip().upper()
    prefix = _CURRENCY_PREFIXES.get(code, code or "BRL")
    if low is not None and high is not None:
        return f"{prefix} {_amount(low)} – {_amount(high)}"
    if low is not None:
        return f"a partir de {prefix} {_amount(low)}"
    return f"até {prefix} {_amount(high)}"


def salary_tooltip(minimum: Any, maximum: Any = None, currency: str | None = None) -> str:
    """Return an explicit tooltip for the unchanged amount/currency supplied by the source."""
    label = format_salary(minimum, maximum, currency)
    return f"Valor original informado pela fonte: {label}" if label else ""


def _mode(value: Any) -> str:
    normalized = re.sub(r"\s+", " ", str(value or "").strip().casefold())
    return _MODE_ALIASES.get(normalized, "")


def _map_location_text(value: str) -> str:
    result = re.sub(r"\bBrazil\b", "Brasil", value, flags=re.IGNORECASE)
    result = re.sub(r"\bEMEA\b", "EMEA", result, flags=re.IGNORECASE)
    result = re.sub(r"\bAPAC\b", "APAC", result, flags=re.IGNORECASE)
    result = re.sub(r"\bAnywhere\b", "Qualquer lugar", result, flags=re.IGNORECASE)
    result = re.sub(r"\bRemote\b", "Remoto", result, flags=re.IGNORECASE)
    result = re.sub(r"\bHybrid\b", "Híbrido", result, flags=re.IGNORECASE)
    result = re.sub(r"\bOn[- ]?site\b", "Presencial", result, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", result).strip(" ,;·-|()")


def format_location(location_label: Any, locations: Any = None, work_mode: Any = None) -> str:
    """Normalize place and work-mode labels without repeating the modality."""
    label = str(location_label or "").strip()
    if not label and locations:
        label = ", ".join(str(item) for item in locations if item) if isinstance(
            locations, (list, tuple, set)
        ) else str(locations).strip()

    mode = _mode(work_mode)
    if not mode:
        for alias, normalized in _MODE_ALIASES.items():
            if re.search(rf"(?<![\w]){re.escape(alias)}(?![\w])", label, re.IGNORECASE):
                mode = normalized
                break
    for alias in _MODE_ALIASES:
        label = re.sub(
            rf"(?<![\w]){re.escape(alias)}(?![\w])", " ", label, flags=re.IGNORECASE
        )
    place = _map_location_text(label)
    place = re.sub(r"[()]", " ", place)
    place = re.sub(r"\s+", " ", place).strip(" ,;·-|()")
    if place and mode and place.casefold() == mode.casefold():
        place = ""
    parts: list[str] = []
    for part in (place, mode):
        if part and all(part.casefold() != existing.casefold() for existing in parts):
            parts.append(part)
    return " · ".join(parts)


def format_level(value: Any) -> str:
    """Translate source seniority labels and collapse repeated/ranged values."""
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    normalized: dict[int, str] = {}
    for candidate in re.split(r"\s*[,;/|+]\s*", raw):
        key = re.sub(r"\s+", " ", candidate.strip().casefold())
        mapped = _LEVELS.get(key)
        if mapped:
            normalized[mapped[0]] = mapped[1]
    if not normalized:
        return raw
    ranks = sorted(normalized)
    if len(ranks) == 1:
        return normalized[ranks[0]]
    if len(ranks) == 2 and ranks == list(range(ranks[0], ranks[-1] + 1)):
        return f"{normalized[ranks[0]]}–{normalized[ranks[-1]]}"
    return normalized[ranks[-1]]


def format_plural(count: Any, singular: str, plural: str | None = None) -> str:
    """Return a noun with the correct simple Portuguese plural."""
    number = _decimal(count) or Decimal("0")
    word = singular if number == 1 else (plural or f"{singular}s")
    return f"{format_number(number)} {word}"


def format_relative_days(days: Any) -> str:
    """Format elapsed whole days using natural Portuguese singular/plural."""
    number = max(0, int(_decimal(days) or 0))
    if number == 0:
        return "hoje"
    return f"há {format_plural(number, 'dia', 'dias')}"


def format_relative_date(value: date | datetime | None, now: datetime | None = None) -> str:
    """Format a date relatively; absolute dates remain available to the template tooltip."""
    if value is None:
        return ""
    reference = now or datetime.now(UTC)
    if isinstance(value, datetime):
        observed = value if value.tzinfo else value.replace(tzinfo=UTC)
        current = reference if reference.tzinfo else reference.replace(tzinfo=UTC)
        days = max(0, (current.date() - observed.date()).days)
    else:
        days = max(0, (reference.date() - value).days)
    return format_relative_days(days)


def format_match_criteria(criteria: Any) -> str:
    """Describe only the criteria the unchanged matching engine actually evaluated."""
    if not isinstance(criteria, dict):
        return "Decomposição por critério indisponível."
    labels = (
        ("technologies", "Competências técnicas"),
        ("activities", "Atividades"),
        ("experience_level", "Nível"),
        ("location_and_work_mode", "Localidade e modalidade"),
        ("education", "Formação"),
        ("role_alignment", "Alinhamento de objetivo"),
    )
    rendered = []
    for key, label in labels:
        criterion = criteria.get(key) or {}
        score = criterion.get("score")
        if criterion.get("available") and score is not None:
            rendered.append(f"{label}: {format_number(score)}%")
    return " · ".join(rendered) if rendered else "Nenhum critério estruturado disponível."


def format_local_datetime(value: datetime | None) -> str:
    """Display UTC timestamps in Brasília time."""
    if value is None:
        return ""
    aware = value if value.tzinfo else value.replace(tzinfo=UTC)
    try:
        local_zone = ZoneInfo("America/Sao_Paulo")
    except ZoneInfoNotFoundError:
        # Minimal containers may lack the IANA database; Brasília currently uses UTC-3.
        local_zone = timezone(timedelta(hours=-3))
    return aware.astimezone(local_zone).strftime("%d/%m/%Y às %H:%M")
