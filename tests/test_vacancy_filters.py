from jobmatch.services.vacancy_filters import filter_vacancies


def _vacancy(
    *,
    title: str = "Estágio em Python",
    location: str = "Brasília - DF, Brasil",
    work_mode: str | None = "híbrido",
    raw_payload: dict | None = None,
) -> dict:
    return {
        "title": title,
        "location_label": location,
        "locations": [location],
        "work_mode": work_mode,
        "raw_payload": raw_payload or {},
    }


def test_location_filter_matches_city_state_without_accent_sensitivity() -> None:
    vacancy = _vacancy()
    assert filter_vacancies([vacancy], {"location": "Brasilia, DF"}) == [vacancy]


def test_location_filter_keeps_brazil_wide_remote_jobs_for_a_city_search() -> None:
    brazil_remote = _vacancy(
        location="Brazil",
        work_mode="remote",
        raw_payload={"country": "BR"},
    )
    worldwide_remote = _vacancy(
        location="Anywhere in the World",
        work_mode="remoto",
    )
    usa_only_remote = _vacancy(
        location="USA Only",
        work_mode="remoto",
        raw_payload={"country": "US"},
    )

    assert filter_vacancies(
        [brazil_remote, worldwide_remote, usa_only_remote],
        {"location": "Brasília - DF", "work_mode": "remoto"},
    ) == [brazil_remote, worldwide_remote]


def test_location_filter_does_not_match_a_different_onsite_city() -> None:
    vacancy = _vacancy(location="São Paulo - SP, Brasil", work_mode="presencial")
    assert filter_vacancies([vacancy], {"location": "Brasília - DF"}) == []


def test_work_mode_filter_excludes_unknown_and_other_modes() -> None:
    remote = _vacancy(location="Brasil", work_mode="remote")
    hybrid = _vacancy(location="Brasília - DF", work_mode="hibrido")
    unknown = _vacancy(location="Brasília - DF", work_mode=None)

    assert filter_vacancies(
        [remote, hybrid, unknown],
        {"work_mode": "hibrido"},
    ) == [hybrid]


def test_filters_are_noop_when_location_and_mode_are_empty() -> None:
    vacancies = [_vacancy(), _vacancy(location="São Paulo - SP")]
    assert filter_vacancies(vacancies, {}) == vacancies
