from pathlib import Path


def read_project_file(relative_path: str) -> str:
    root = Path(__file__).resolve().parents[1]
    return (root / relative_path).read_text(encoding="utf-8")


def test_vacancy_filters_keep_existing_controls_and_server_sort_links() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    for hook in (
        "data-match-search-filter",
        "data-match-mode-filter",
        "data-match-job-level-filter",
        "data-match-city-filter",
        "data-match-currency-filter",
        "data-match-salary-min-filter",
        "data-match-salary-max-filter",
        "data-match-filter",
        "data-match-view",
        "data-sort=",
    ):
        assert hook in dashboard
    assert "data-more-match-filters" in dashboard
    assert "data-match-filter-drawer-close" in dashboard
    assert "data-preserve-scroll" in dashboard
    assert "match-filter-drawer-open" in script
    assert "setMatchListLoading(true)" in script
    assert ".match-filter-sticky" in css


def test_vacancy_cards_use_consistent_cta_and_semantic_visual_metadata() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    assert "match-card-hitarea" in dashboard
    assert 'data-company-name="{{ item.posting.company_name|html_text }}"' in dashboard
    assert "Ver vaga" in dashboard
    assert "data-posting-freshness=" in dashboard
    assert "|match_criteria" in dashboard
    assert "data-avatar-tone" in script
    assert "48 * 60 * 60 * 1000" in script
    assert ".match-card-skeleton" in css


def test_match_filter_drawer_is_keyboard_operable_and_does_not_change_routes() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")

    assert 'role="dialog" aria-modal="true"' in dashboard
    assert "data-match-filter-drawer-close" in dashboard
    assert 'event.key === "Escape"' in script
    assert "matchFilterDrawerCloseButtons[0]?.focus" in script
    assert "/dashboard?sort=score&page=1" in dashboard


def test_compact_filter_bar_keeps_controls_and_hides_inactive_clear_action() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    css = read_project_file("static/css/redesign.css")

    assert 'class="match-filter-row"' in dashboard
    assert 'class="match-toolbar"' in dashboard
    assert 'class="match-filter-info"' in dashboard
    assert 'data-reset-all-match-filters' in dashboard
    assert ".match-filter-sticky {\n  display: block;\n  min-height: 56px;" in css
    clear_rule = (
        ".match-filter-drawer-footer "
        "[data-reset-all-match-filters][disabled] { display: none !important; }"
    )
    assert clear_rule in css


def test_vacancy_card_presentation_keeps_two_skill_rows_and_verification_tooltips() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    assert "Nenhuma lacuna identificada." not in dashboard
    assert "class=\"availability-dot availability-active\"" in dashboard
    assert "data-availability-verified=" in dashboard
    assert "Verificada em " in dashboard
    assert "hydrateAvailabilityFreshness" in script
    assert "String((hash % 8) + 1)" in script
    assert "score_band = 'high' if score_value >= 80 else 'good' if score_value >= 70" in dashboard
    assert ".company-avatar[data-avatar-tone=\"8\"]" in css
    assert ".match-explanation-body { animation: match-details-enter 180ms ease both; }" in css


def test_unverified_postings_show_a_text_status_with_tooltip() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    css = read_project_file("static/css/redesign.css")

    assert 'class="availability-dot availability-unverified"' in dashboard
    assert '>Não verificada</span>' in dashboard
    assert "A fonte ainda não confirmou a disponibilidade desta vaga." in dashboard
    assert ".availability-freshness.is-unverified" in css
    assert "profile-process-stepper li strong { font-size: var(--type-12); }" in css
    assert ".match-footer { margin-top: auto; }" in css
    assert ".match-meta-item + .match-meta-item::before" in css


def test_filter_controls_move_into_a_mobile_sheet_and_remain_single_instance() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    assert 'data-filter-sheet-primary' in dashboard
    assert 'data-filter-sheet-score' in dashboard
    assert 'data-filter-sheet-results' in dashboard
    assert 'data-match-filter-apply' in dashboard
    assert 'data-more-filter-label' in dashboard
    assert "resetAllMatchFilters.hidden = activeFilters.length === 0;" in script
    assert 'window.matchMedia("(max-width: 1023px)")' in script
    assert 'responsiveFilterPlaceholders' in script
    assert 'filterSheetPrimarySlot?.append(node)' in script
    assert 'matchResultsToolbar' in script
    assert '.match-filter-sheet-controls' in css
    assert '@media (min-width: 1024px)' in css
    assert '@media (max-width: 1023px)' in css
    assert 'height: 56px;' in css
    assert '.match-filter-drawer-footer [data-match-filter-apply]' in css
    assert '.match-filter-drawer-panel a[href]' in script


def test_match_cards_use_a_solid_primary_action_and_one_footer_divider() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    css = read_project_file("static/css/redesign.css")

    assert "class=\"availability-dot availability-unverified\"" in dashboard
    assert ">Não verificada</span>" in dashboard
    assert ">Verificada</span>" in dashboard
    assert 'class="match-explanation-icon"' not in dashboard
    assert 'class="match-explanation-chevron"' in dashboard
    assert "{% if item.result.requirements_missing %}" in dashboard
    assert "Nenhuma lacuna identificada." not in dashboard
    assert ".match-actions .match-primary-action" in css
    assert "background: var(--brand-primary);" in css
    assert "color: var(--neutral-0) !important;" in css
    match_meta_rules = (
        ".match-meta {\n"
        "  gap: var(--space-2) var(--space-4);\n"
        "  padding: var(--space-2) 0;\n"
        "  border-top: 0;\n"
        "  border-bottom: 0;"
    )
    assert match_meta_rules in css
    assert ".match-explanation-icon { display: none !important; }" in css
    assert "@media (max-width: 767px)" in css


def test_pagination_is_centered_and_compact_on_mobile() -> None:
    dashboard = read_project_file("templates/dashboard.html")
    css = read_project_file("static/css/redesign.css")

    assert 'class="pagination-mobile-current"' in dashboard
    assert "{{ dashboard_page }} de {{ dashboard_pages }}" in dashboard
    assert 'class="pagination-pages" aria-label="Escolher página"' in dashboard
    assert ".pagination-numbered > a," in css
    assert "min-width: 40px;" in css
    assert ".pagination-pages > .is-current" in css
    assert "cursor: not-allowed;" in css
    assert "@media (max-width: 620px)" in css
    assert ".pagination-pages { display: none; }" in css



def test_company_avatar_initial_uses_decoded_source_name() -> None:
    dashboard = read_project_file("templates/dashboard.html")

    assert '{{ item.posting.company_name|html_text|first|upper }}' in dashboard
    assert '{{ item.posting.company_name[:1]|upper }}' not in dashboard


def test_vacancy_metadata_is_inline_and_footer_actions_share_one_row() -> None:
    css = read_project_file("static/css/redesign.css")

    assert "display: flex;\n  flex-wrap: nowrap;\n  min-width: 0;\n  margin-top: 0;" in css
    assert ".match-meta > span {\n  min-height: 0;\n  padding: 0;\n  border: 0;" in css
    assert ".match-meta .match-meta-location-mode { flex: 0 1 auto; }" in css
    assert ".match-footer {\n  display: flex;\n  min-width: 0;\n  flex-wrap: nowrap;" in css
    assert ".match-actions { display: flex; width: auto; flex: 0 0 auto;" in css
