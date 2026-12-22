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

    for tab in ("recent", "automation", "checklist"):
        assert f'data-activity-tab="{tab}"' in dashboard
        assert f'data-activity-panel="{tab}"' in dashboard
    assert 'data-activity-tab="manual"' not in dashboard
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
