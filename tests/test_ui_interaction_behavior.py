import re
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


def test_post_actions_announce_feedback_and_toasts_stay_outside_layout() -> None:
    base = read_project_file("templates/base.html")
    script = read_project_file("static/js/app.js")
    styles = read_project_file("static/css/redesign.css")

    toast_markup = (
        'class="toast-region" data-toast-region role="status" '
        'aria-live="polite" aria-atomic="true"'
    )
    assert toast_markup in base
    assert 'const toast = $("[data-toast-region]")' in script
    assert "notify: true" in script
    assert 'announce(pageFeedback(parsed, landingUrl))' in script
    assert "font-size: var(--type-13);" in styles
    assert "position: fixed;" in read_project_file("static/css/styles.css")
    assert "@media (prefers-reduced-motion: reduce)" in styles


def test_custom_selects_use_native_button_comboboxes_with_keyboard_support() -> None:
    script = read_project_file("static/js/design-system.js")
    dashboard = read_project_file("templates/dashboard.html")
    styles = read_project_file("static/css/design-system.css")

    assert 'document.createElement("button")' in script
    assert 'trigger.type = "button"' in script
    assert 'trigger.setAttribute("role", "combobox")' in script
    assert 'trigger.setAttribute("aria-haspopup", "listbox")' in script
    assert 'trigger.setAttribute("aria-expanded", "false")' in script
    assert 'trigger.disabled = select.disabled' in script
    assert 'item.setAttribute("role", "option")' in script
    assert 'listbox.setAttribute("role", "listbox")' in script
    assert 'if (event.key === "ArrowDown")' in script
    assert 'if (event.key === "ArrowUp")' in script
    assert 'if (event.key === "Escape")' in script
    assert ".ds-select-trigger:focus-visible" in styles

    for control_id in (
        "match-mode-filter",
        "match-level-filter",
        "match-currency-filter",
        "manual-search-source",
        "manual-search-mode",
        "manual-search-level",
        "manual-search-contract",
    ):
        assert f'id="{control_id}"' in dashboard


def test_manual_search_keeps_native_drawer_and_activity_tab_entry() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    styles = read_project_file("static/css/redesign.css")

    assert '<dialog class="search-manual-dialog"' in dashboard
    assert 'data-manual-search-dialog' in dashboard
    assert 'data-manual-search-open' in dashboard
    assert 'data-manual-search-close' in dashboard
    assert 'data-activity-tab="manual"' in dashboard
    assert 'data-activity-panel="manual"' in dashboard
    assert 'data-manual-search-open' in dashboard
    assert 'action="/dashboard/search"' in dashboard
    assert 'data-ajax-form data-manual-search-form' in dashboard
    assert 'dialog.showModal()' in script
    assert 'dialog.close()' in script
    assert 'event.target === manualSearchDialog' in script
    assert 'form.matches("[data-manual-search-form]")' in script
    assert ".search-manual-dialog::backdrop" in styles
    assert "manual-search-drawer-open" in styles


def test_search_activity_starts_collapsed_with_manual_search_tab() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    styles = read_project_file("static/css/redesign.css")

    assert 'id="search-activity-content" data-activity-content hidden' in dashboard
    assert (
        'data-activity-toggle aria-expanded="false" aria-controls="search-activity-content"'
        in dashboard
    )
    assert '<span data-activity-toggle-label>Ver atividade</span>' in dashboard
    assert 'data-activity-tab="manual"' in dashboard
    assert 'data-activity-panel="manual"' in dashboard
    assert 'data-manual-search-open' in dashboard
    assert 'data-activity-tab="recent"' in dashboard
    assert 'data-activity-tab="automation"' in dashboard
    assert 'data-activity-tab="checklist"' in dashboard

    activity_content = dashboard.split('id="search-activity-content"', 1)[1].split(
        '<dialog class="search-manual-dialog"', 1
    )[0]
    assert "id=\"activity-panel-recent\"" in activity_content
    assert "id=\"activity-panel-manual\"" in activity_content
    assert "id=\"activity-panel-automation\"" in activity_content
    assert "id=\"activity-panel-checklist\"" in activity_content
    assert 'data-manual-search-dialog' in dashboard
    assert 'dialog.showModal()' in script
    assert 'function setActivityExpanded(expanded)' in script
    assert 'toggle.setAttribute("aria-expanded", String(expanded))' in script
    assert 'activityExpanded: !($("[data-activity-content]")?.hidden ?? true)' in script
    assert 'setActivityExpanded(uiState.activityExpanded)' in script
    assert 'window.addEventListener("hashchange", revealActivityFromHash)' in script
    assert ".search-activity-content[hidden] { display: none !important; }" in styles


def test_custom_select_button_tracks_native_select_disabled_state() -> None:
    script = read_project_file("static/js/design-system.js")

    assert 'trigger.disabled = select.disabled' in script
    assert 'trigger.setAttribute("aria-disabled", String(select.disabled))' in script
    assert 'select.addEventListener("change", () => syncSelect(select))' in script
    assert 'function syncSelect(select)' in script


def test_repeated_drawer_and_dropzone_controls_use_collections() -> None:
    script = read_project_file("static/js/app.js")
    for selector in (
        "[data-manual-search-open]",
        "[data-manual-search-close]",
        "[data-application-dropzone].is-drop-target",
    ):
        assert f'$$("{selector}").forEach' in script
        assert not re.search(rf'(?<!\$)\$\("{re.escape(selector)}"\)\.forEach', script)


def test_match_filter_initialization_uses_collection_and_toolbar_does_not_overlap() -> None:
    script = read_project_file("static/js/app.js")
    styles = read_project_file("static/css/redesign.css")
    assert '...$$(".match-primary-select")' in script
    assert '...$(".match-primary-select")' not in script
    assert ".match-filter-panel .match-filter-sticky {" in styles
    assert "max-height: none;" in styles

def test_filter_drawer_close_buttons_are_a_collection() -> None:
    script = read_project_file("static/js/app.js")
    assert 'const matchFilterDrawerCloseButtons = $$("[data-match-filter-drawer-close]");' in script

def test_outer_filter_panel_is_not_sticky() -> None:
    styles = read_project_file("static/css/redesign.css")
    assert ".page-content .match-filter-panel {" in styles
    assert "position: relative;\n    top: auto;\n    z-index: auto;" in styles
