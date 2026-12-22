from datetime import UTC, date, datetime

from jinja2 import Environment
from markupsafe import Markup

from jobmatch.web.formatters import (
    decode_entities,
    format_level,
    format_location,
    format_match_criteria,
    format_number,
    format_plural,
    format_relative_date,
    format_relative_days,
    format_salary,
    salary_tooltip,
)


def test_decode_entities_decodes_common_numeric_and_named_entities() -> None:
    assert decode_entities("R&amp;D &#038; QA &#8211; DevOps") == "R&D & QA – DevOps"


def test_decoded_text_remains_escaped_by_jinja() -> None:
    environment = Environment(autoescape=True)
    environment.filters["html_text"] = decode_entities
    rendered = environment.from_string("{{ value|html_text }}").render(
        value="&lt;script&gt;alert(1)&lt;/script&gt;"
    )
    assert rendered == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert not isinstance(decode_entities("<script>"), Markup)


def test_salary_formatting_handles_ranges_single_values_and_zero() -> None:
    assert format_salary(184000, 318000, "USD") == "USD 184.000 – 318.000"
    assert format_salary(6000, 8000, "BRL") == "R$ 6.000 – 8.000"
    assert format_salary(6000, None, "BRL") == "a partir de R$ 6.000"
    assert format_salary(None, 8000, "BRL") == "até R$ 8.000"
    assert format_salary(0, 0, "BRL") == ""
    assert format_salary(None, None, "USD") == ""
    assert "USD 184.000 – 318.000" in salary_tooltip(184000, 318000, "USD")


def test_number_and_plural_formatting_use_pt_br_grouping() -> None:
    assert format_number(1188) == "1.188"
    assert format_plural(1, "dia", "dias") == "1 dia"
    assert format_plural(3, "dia", "dias") == "3 dias"
    assert format_plural(1, "destaque", "destaques") == "1 destaque"
    assert format_plural(3, "anúncio", "anúncios") == "3 anúncios"


def test_locations_are_normalized_and_modality_is_not_repeated() -> None:
    assert format_location("Brazil · Remote", None, "remote") == "Brasil · Remoto"
    assert format_location("Remote", None, "remote") == "Remoto"
    assert format_location("Brasília, DF", None, "Remoto") == "Brasília, DF · Remoto"
    assert format_location("Anywhere", None, None) == "Qualquer lugar"
    assert format_location("APAC", None, "remote") == "APAC · Remoto"
    assert format_location("Brazil (Remote)", None, "remote") == "Brasil · Remoto"
    assert format_location("Remote · Remote", None, "remote") == "Remoto"


def test_levels_are_translated_and_duplicate_or_multiple_levels_are_collapsed() -> None:
    assert format_level("Entry-Level, Junior") == "Júnior"
    assert format_level("Junior, Midweight") == "Júnior–Pleno"
    assert format_level("Junior, Midweight, Senior") == "Sênior"
    assert format_level("Lead") == "Líder"
    assert format_level("Intern") == "Estágio"
    assert format_level("Nível especializado") == "Nível especializado"


def test_relative_dates_and_match_criteria_describe_only_available_data() -> None:
    assert format_relative_days(0) == "hoje"
    assert format_relative_days(1) == "há 1 dia"
    assert format_relative_days(3) == "há 3 dias"
    assert (
        format_relative_date(
            date(2026, 12, 21),
            datetime(2026, 12, 22, tzinfo=UTC),
        )
        == "há 1 dia"
    )
    assert format_match_criteria({
        "experience_level": {"available": True, "score": 75},
        "location_and_work_mode": {"available": True, "score": 100},
        "technologies": {"available": False, "score": None},
    }) == "Nível: 75% · Localidade e modalidade: 100%"
