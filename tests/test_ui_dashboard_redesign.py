from pathlib import Path


def read_project_file(relative_path: str) -> str:
    root = Path(__file__).resolve().parents[1]
    return (root / relative_path).read_text(encoding="utf-8")


def test_dashboard_uses_equal_kpis_and_best_match_fallback() -> None:
    kpis = read_project_file("templates/partials/dashboard_kpis_live.html")
    css = read_project_file("static/css/redesign.css")

    assert "dashboard_best_match_score|number" in kpis
    assert "Melhor match" in kpis
    assert 'data-dashboard-metric="best-match"' in kpis
    assert 'data-dashboard-metric="saved"' in kpis
    assert "Nenhuma vaga alcançou 85%" in kpis
    assert "grid-template-columns: repeat(4, minmax(0, 1fr))" in css
    assert "--type-32" in css
    assert "font-variant-numeric: tabular-nums" in css


def test_dashboard_activity_tabs_keep_existing_panels_in_the_document() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    for tab in ("recent", "manual", "automation", "checklist"):
        assert f'data-activity-tab="{tab}"' in dashboard
        assert f'data-activity-panel="{tab}"' in dashboard
    assert 'data-activity-tab="manual"' in dashboard
    assert 'id="activity-panel-manual"' in dashboard
    assert 'data-activity-panel="manual"' in dashboard
    assert 'data-manual-search-open' in dashboard
    assert 'id="search-activity-content" data-activity-content hidden' in dashboard
    assert 'data-activity-toggle aria-expanded="false"' in dashboard
    assert 'aria-label="Atividade de busca"' in dashboard
    assert "partials/dashboard_overview_live.html" in dashboard
    assert "partials/automation_history.html" in dashboard
    assert "activateActivityTab" in script
    assert "ArrowRight" in script
    assert "search-activity-tabs" in css


def test_dashboard_never_shows_unresolved_countdown_placeholders() -> None:
    automatic = read_project_file("templates/partials/dashboard_automatic_search_live.html")
    availability = read_project_file("templates/partials/dashboard_availability_live.html")

    assert "--h --min --s" not in automatic
    assert "--h --min --s" not in availability
    assert "Aguardando próximo ciclo" in automatic
    assert "Aguardando próxima verificação" in availability


def test_activity_empty_state_opens_manual_search_drawer() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")

    assert 'data-manual-search-open' in dashboard
    assert '$("[data-manual-search-open]")' in script
    assert 'dialog.showModal()' in script


def test_dashboard_orders_matches_before_activity_and_sources() -> None:
    dashboard = read_project_file("templates/dashboard.html")

    intro_position = dashboard.index('class="dashboard-intro"')
    kpis_position = dashboard.index('include "partials/dashboard_kpis_live.html"')
    matches_position = dashboard.index('class="matches-section"')
    activity_position = dashboard.index('class="search-activity-section"')
    sources_position = dashboard.index('class="sources-summary-panel"')

    assert intro_position < kpis_position
    assert matches_position < activity_position < sources_position
    assert 'class="featured-matches-guidance"' in dashboard


def test_completed_profile_uses_compact_readiness_banner_and_hides_full_checklist() -> None:
    overview = read_project_file("templates/partials/dashboard_overview_live.html")
    styles = read_project_file("static/css/redesign.css")

    assert "{% if profile_approved and sources_ready %}" in overview
    assert 'class="readiness-approved-banner"' in overview
    assert "{% if journey_completed < 3 %}" in overview
    assert ".readiness-approved-banner" in styles


def test_display_formatters_are_applied_to_vacancy_text_and_match_evidence() -> None:
    routes = read_project_file("src/jobmatch/web/routes.py")
    dashboard = read_project_file("templates/dashboard.html")
    applications = read_project_file("templates/applications.html")
    css = read_project_file("static/css/redesign.css")

    assert '"html_text": decode_entities' in routes
    assert '|html_text' in dashboard
    assert '|html_text' in applications
    assert '|salary(' in dashboard
    assert '|location_label(' in dashboard
    assert '|level_label' in dashboard
    assert '|match_criteria' in dashboard
    assert 'class="match-evidence-badge"' in dashboard
    assert 'clip-path: inset(50%)' in css
    assert '@media print' in css


def test_overview_featured_matches_are_flat_and_use_a_tooltip_for_freshness_note() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    css = read_project_file("static/css/redesign.css")

    assert "🎯 MATCHING" not in dashboard
    assert "class=\"matches-freshness-note\"" not in dashboard
    assert 'class="matches-freshness-info"' in dashboard
    freshness_tooltip = (
        "A data de publicação e a última aparição na fonte são informações diferentes."
    )
    assert freshness_tooltip in dashboard
    assert 'class="featured-matches"' in dashboard
    assert "grid-template-columns: repeat(3, minmax(0, 1fr))" in css
    assert "scroll-snap-type: x mandatory" in css
    assert ".featured-matches {\n  padding: 0;" in css


def test_overview_activity_recent_card_is_flat_and_manual_search_has_a_tab_panel() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    css = read_project_file("static/css/redesign.css")
    script = read_project_file("static/js/app.js")

    assert 'id="activity-tab-manual"' in dashboard
    assert 'id="activity-panel-manual"' in dashboard
    assert 'data-activity-panel="manual"' in dashboard
    assert 'data-manual-search-open' in dashboard
    assert "dialog.showModal()" in script
    assert ".search-activity-section .recent-searches-card" in css
    assert "background: transparent;" in css


def test_visible_templates_do_not_use_parenthetical_plural_placeholders() -> None:
    root = Path(__file__).resolve().parents[1]
    paths = (
        "templates/dashboard.html",
        "templates/applications.html",
        "templates/sources.html",
        "templates/profile_status.html",
        "templates/partials/automation_history.html",
        "templates/partials/dashboard_availability_live.html",
        "templates/partials/dashboard_overview_live.html",
    )
    legacy_forms = (
        "vaga(s)",
        "anúncio(s)",
        "candidatura(s)",
        "fonte(s)",
        "plataforma(s)",
        "dia(s)",
        "novo(s)",
        "alterado(s)",
    )
    for path in paths:
        content = (root / path).read_text(encoding="utf-8").casefold()
        for legacy in legacy_forms:
            assert legacy not in content, f"{legacy} remains in {path}"



def test_dashboard_result_totals_use_pt_br_grouping() -> None:
    dashboard = read_project_file("templates/dashboard.html")

    assert '{{ dashboard_total|number }}' in dashboard
    assert 'de {{ dashboard_total|number }} no total' in dashboard
    assert '<span>de {{ dashboard_total|number }}</span>' in dashboard
    assert '{{ match_rows|length|number }} resultados nesta página' in dashboard


def test_advanced_filter_drawer_has_currency_prefixes_and_sticky_actions() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    styles = read_project_file("static/css/redesign.css")
    script = read_project_file("static/js/app.js")

    assert 'class="match-salary-range"' in dashboard
    assert 'data-salary-currency-prefix' in dashboard
    assert 'data-reset-all-match-filters>Limpar' in dashboard
    assert 'data-match-filter-apply>Aplicar filtros' in dashboard
    assert "width: min(420px, calc(100vw - 32px));" in styles
    assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in styles
    assert "position: sticky;" in styles
    assert 'currencyPrefixes[selectedCurrency]' in script
    assert 'navigateOverviewFilters' in script
    assert '.match-filter-drawer-panel .match-salary-range' in styles
    assert 'grid-template-columns: minmax(0, 1fr);' in styles


def test_profile_metrics_use_localized_singular_and_plural_labels() -> None:
    profile = read_project_file("templates/profile_status.html")

    for singular in (
        "Experiência",
        "Formação",
        "Competência",
        "Certificação",
        "Repositório público",
        "Repositório analisado",
        "Linguagem",
        "Tópico",
    ):
        assert f"|plural('{singular}'" in profile
    assert "|number" in profile


def test_recent_search_count_is_natural_portuguese_text() -> None:
    dashboard = read_project_file("templates/dashboard.html")

    assert "|plural('consulta', 'consultas')" in dashboard
    assert '"/06"' not in dashboard
    assert '"%02d"' not in dashboard


def test_vacancy_cards_use_compact_dimensions_and_clear_action_sizes() -> None:
    styles = read_project_file("static/css/redesign.css")

    assert ".match-card { min-height: 20rem; }" in styles
    assert ".match-card-main { padding: 20px; }" in styles
    assert "height: 36px;" in styles
    assert "width: 36px;" in styles
    assert "font-size: var(--type-14);" in styles
    assert ".featured-matches-heading h3 {\n  font-size: var(--type-16);" in styles


def test_overview_automation_uses_operational_readiness() -> None:
    overview = read_project_file("templates/partials/dashboard_overview_live.html")

    assert "{% if automation_operational %}Ativa" in overview
    assert "jobicy_source_ready" not in overview
    assert "{{ automation_profile_ready }}:{{ automation_sources_ready }}" in overview
