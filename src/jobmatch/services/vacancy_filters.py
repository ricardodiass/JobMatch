"""Shared local filters for normalized vacancy records."""

import unicodedata


_ALLOWED_WORK_MODES = {"remoto", "hibrido", "presencial"}
_LOCATION_KEYS = (
    "city",
    "state",
    "country",
    "region",
    "location",
    "jobGeo",
    "jobLocation",
)
_WORLDWIDE_MARKERS = (
    "anywhere",
    "worldwide",
    "world wide",
    "global",
    "todo o mundo",
    "qualquer lugar",
)


def _fold(value: object) -> str:
    """Normalize accents and punctuation for reliable, language-neutral matching."""
    decomposed = unicodedata.normalize("NFKD", str(value or "").casefold())
    unaccented = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    normalized = "".join(character if character.isalnum() else " " for character in unaccented)
    return " ".join(normalized.split())


def _normalized_work_mode(value: object) -> str | None:
    normalized = _fold(value)
    if normalized in {"remote", "remoto", "home office", "homeoffice"}:
        return "remoto"
    if normalized in {"hybrid", "hibrido"}:
        return "hibrido"
    if normalized in {"onsite", "on site", "presencial", "office"}:
        return "presencial"
    return None


def _location_text(vacancy: dict[str, object]) -> str:
    values: list[str] = []
    for key in ("location_label", "locations"):
        value = vacancy.get(key)
        if isinstance(value, list):
            values.extend(str(item) for item in value if item)
        elif value:
            values.append(str(value))

    payload = vacancy.get("raw_payload")
    if isinstance(payload, dict):
        for key in _LOCATION_KEYS:
            value = payload.get(key)
            if value:
                values.append(str(value))

    return _fold(" ".join(values))


def _is_brazil_location(vacancy: dict[str, object], location_text: str) -> bool:
    if "brazil" in location_text or "brasil" in location_text:
        return True

    payload = vacancy.get("raw_payload")
    if isinstance(payload, dict):
        country = _fold(payload.get("country"))
        return country in {"br", "bra", "brazil", "brasil"}
    return False


def _is_worldwide_remote(location_text: str) -> bool:
    return any(marker in location_text for marker in _WORLDWIDE_MARKERS)


def _matches_location(vacancy: dict[str, object], requested: str) -> bool:
    location_text = _location_text(vacancy)
    requested_text = _fold(requested)
    if not requested_text:
        return True
    if requested_text in location_text:
        return True

    # A remote role explicitly available in Brazil can be relevant to a city
    # search even when the provider reports only the country, not the city.
    if _normalized_work_mode(vacancy.get("work_mode")) == "remoto":
        return _is_brazil_location(vacancy, location_text) or _is_worldwide_remote(
            location_text
        )
    return False


def filter_vacancies(
    vacancies: list[dict[str, object]],
    filters: dict[str, str],
) -> list[dict[str, object]]:
    """Apply locality and work-mode filters after source-specific normalization.

    Location filtering keeps Brazil-wide and unrestricted worldwide remote jobs
    when a Brazilian city is requested. Roles with a conflicting country
    restriction or missing location evidence are not treated as matches.
    """
    requested_location = str(filters.get("location") or "").strip()
    requested_work_mode = str(filters.get("work_mode") or "").strip().casefold()

    if len(requested_location) > 100:
        raise ValueError("A localidade deve ter no máximo 100 caracteres.")
    if requested_work_mode and requested_work_mode not in _ALLOWED_WORK_MODES:
        raise ValueError("A modalidade de trabalho selecionada não é válida.")

    if not requested_location and not requested_work_mode:
        return vacancies

    filtered: list[dict[str, object]] = []
    for vacancy in vacancies:
        if requested_work_mode and _normalized_work_mode(
            vacancy.get("work_mode")
        ) != requested_work_mode:
            continue
        if requested_location and not _matches_location(vacancy, requested_location):
            continue
        filtered.append(vacancy)

    return filtered
