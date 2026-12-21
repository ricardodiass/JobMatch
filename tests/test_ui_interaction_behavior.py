from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_project_file(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_repeated_controls_are_selected_as_collections() -> None:
    script = read_project_file("static/js/app.js")

    assert 'Array.from(document.querySelectorAll(".match-card[data-match-card]"))' in script
    assert 'Array.from(document.querySelectorAll("[data-match-view]"))' in script
    assert 'Array.from(document.querySelectorAll("[data-match-filter]"))' in script
    assert 'Array.from(document.querySelectorAll("[data-source-status-tab]"))' in script
    assert 'Array.from(document.querySelectorAll("[data-source-card]"))' in script


def test_dashboard_updates_preserve_dom_and_viewport() -> None:
    script = read_project_file("static/js/app.js")

    assert "function morphChildren(currentParent, freshParent)" in script
    assert "function patchElementInPlace(current, fresh)" in script
    assert "fetchAndPatchPage" in script
    assert "form[data-ajax-form]" in script
    assert "sortScrollStorageKey" not in script
    assert "sessionStorage.setItem(\"jobmatch.dashboard.sort-scroll\"" not in script
    assert "currentFragment.replaceWith(" not in script
    assert "automationHistoryCard.replaceWith(" not in script


def test_global_search_submits_to_server_and_is_independent_of_page_filter() -> None:
    base = read_project_file("templates/base.html")
    script = read_project_file("static/js/app.js")
    routes = read_project_file("src/jobmatch/web/routes.py")

    assert (
        'role="search" aria-label="Buscar oportunidades" '
        'action="/dashboard#matches" method="get"'
    ) in base
    assert 'type="search" name="q"' in base
    assert "dashboard_search_query.split()" in routes
    assert "cast(JobPosting.technologies, String)" in routes
    assert "dashboard_search_query" in routes
    assert 'topbarMatchSearch?.addEventListener("input"' not in script


def test_profile_evidence_expansion_is_separate_and_width_constrained() -> None:
    template = read_project_file("templates/profile_status.html")
    styles = read_project_file("static/css/styles.css")

    assert (
        'class="profile-feedback-tags" '
        'aria-label="Competências identificadas no currículo"'
    ) in template
    assert '.profile-feedback-more {\n  display: block;\n  width: 100%;' in styles
    assert (
        ".profile-feedback-tags > span,\n"
        ".profile-feedback-tags-more > span {\n  box-sizing: border-box;"
    ) in styles


def test_same_page_actions_have_ajax_and_loading_feedback() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    overview = read_project_file("templates/partials/dashboard_overview_live.html")
    availability = read_project_file("templates/partials/dashboard_availability_live.html")
    sources = read_project_file("templates/sources.html")
    applications = read_project_file("templates/applications.html")

    assert 'data-ajax-form data-manual-search-form' in dashboard
    verify_form = dashboard.split('action="/dashboard/verify-statuses"', 1)[1].split(">", 1)[0]
    assert "data-ajax-form" in verify_form
    assert 'data-ajax-form' in overview
    assert 'data-ajax-form' in availability
    assert sources.count("data-ajax-form") == 4
    assert applications.count("data-ajax-form") == 2
    assert 'data-loading-label="Recalculando…"' in overview
    assert 'data-loading-label="Salvando…"' in applications
