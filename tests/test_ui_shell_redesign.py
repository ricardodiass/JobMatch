from pathlib import Path


def read_project_file(relative_path: str) -> str:
    root = Path(__file__).resolve().parents[1]
    return (root / relative_path).read_text(encoding="utf-8")


def test_shell_has_collapsible_sidebar_with_mobile_drawer_fallback() -> None:
    base = read_project_file("templates/base.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    assert "data-sidebar-collapse-toggle" in base
    assert "document.documentElement.dataset.sidebar" in base
    assert 'data-tooltip="Visão geral"' in base
    assert "jobmatch.sidebar" in script
    assert "isMobileSidebar" in script
    assert "sidebar-drawer-open" in script
    assert "--sidebar-collapsed-width" in css
    assert "@media (max-width: 820px)" in css


def test_command_palette_is_keyboard_accessible_and_uses_existing_search() -> None:
    base = read_project_file("templates/base.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    assert 'role="dialog" aria-modal="true"' in base
    assert 'role="searchbox"' in base
    assert "data-command-open" in base
    assert "command-palette" in script
    assert "jobmatch.command.search" in script
    assert 'event.key.toLowerCase() === "k"' in script
    assert "command-palette-open" in css


def test_shell_uses_profile_github_handle_for_workspace_avatar() -> None:
    base = read_project_file("templates/base.html")

    assert "workspace_handle =" in base
    assert "profile.github_url" in base
    assert "{{ workspace_handle[:2]|upper }}" in base
    assert "Perfil do GitHub conectado" in base


def test_shell_styles_load_after_existing_design_system() -> None:
    base = read_project_file("templates/base.html")

    assert base.index("/css/design-system.css") < base.index("/css/redesign.css")


def test_typography_tokens_use_inter_stack_and_opentype_features() -> None:
    css = read_project_file("static/css/design-system.css")

    assert "--font-family-sans: Inter, system-ui, sans-serif;" in css
    assert 'font-feature-settings: "cv11" 1, "ss01" 1;' in css
    assert "font-variant-numeric: tabular-nums;" in css
    assert "--line-body: 1.5;" in css


def test_workspace_surfaces_and_sticky_bars_are_opaque_and_layered() -> None:
    tokens = read_project_file("static/css/design-system.css")
    shell = read_project_file("static/css/redesign.css")

    assert "--surface-1: #ffffff;" in tokens
    assert "--surface-2: #f7f9fc;" in tokens
    assert "--border-subtle: rgba(255, 255, 255, 0.09);" in tokens
    assert "0 1px 2px rgba(16, 24, 40, 0.06), 0 4px 12px rgba(16, 24, 40, 0.04)" in tokens
    assert ".topbar {\n  position: sticky;\n  top: 0;" in shell
    assert ".match-filter-sticky {\n  position: sticky;" in shell
    assert "background: var(--surface-1);" in shell


def test_source_rows_show_identity_type_relative_collection_and_exception_risk() -> None:
    sources = read_project_file("templates/sources.html")
    dashboard = read_project_file("templates/dashboard.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/redesign.css")

    assert 'class="source-avatar"' in sources
    assert 'class="source-kind-chip"' in sources
    assert 'data-source-collected-at=' in sources
    assert "Última coleta em " in sources
    assert "Risco moderado em todas as fontes do catálogo." in sources
    assert 'source.risk_level != \'medium\'' in sources
    assert "source-mini-avatar" in dashboard
    assert "hydrateSourceCollectionTimes" in script
    assert ".source-summary {" in css


def test_responsive_breakpoints_and_accessibility_hooks_cover_workspace_surfaces() -> None:
    shell = read_project_file("static/css/redesign.css")
    tokens = read_project_file("static/css/design-system.css")
    dashboard = read_project_file("templates/dashboard.html")
    sources = read_project_file("templates/sources.html")
    profile = read_project_file("templates/profile_status.html")
    applications = read_project_file("templates/applications.html")
    script = read_project_file("static/js/app.js")

    for breakpoint in (
        "@media (max-width: 1200px)",
        "@media (max-width: 820px)",
        "@media (max-width: 620px)",
        "@media (max-width: 390px)",
    ):
        assert breakpoint in shell
    assert ":where(:focus-visible)" in tokens
    assert "@media (prefers-reduced-motion: reduce)" in tokens
    assert 'role="tablist" aria-label="Atividade de busca"' in dashboard
    assert 'aria-label="Compatibilidade de ' in dashboard
    assert 'class="source-expand" aria-hidden="true"' in sources
    assert 'aria-label="{{ step.label }} —' in profile
    drag_handle_hook = (
        'data-application-drag-handle '
        'aria-describedby="application-board-help" aria-label='
    )
    assert drag_handle_hook in applications
    assert 'event.key === "ArrowRight"' in script
    assert ".match-meta-location-mode { min-width: 0; max-width: 42%; flex: 1 1 42%; }" in shell


def test_touch_controls_have_minimum_target_height() -> None:
    shell = read_project_file("static/css/redesign.css")

    assert ".match-filters .filter-pill { min-height: 40px; }" in shell
    assert ".match-more-filters > summary" in shell
    assert ".application-drag-handle" in shell


def test_inter_is_self_hosted_with_latin_subsets_and_preload() -> None:
    from pathlib import Path

    css = read_project_file("static/css/design-system.css")
    base = read_project_file("templates/base.html")
    font_dir = Path(__file__).resolve().parents[1] / "static" / "fonts"

    for subset in ("latin", "latin-ext"):
        for weight in (400, 500, 600, 700):
            filename = f"inter-{subset}-{weight}.woff2"
            font_path = font_dir / filename
            assert font_path.is_file()
            assert font_path.read_bytes().startswith(b"wOF2")
            assert f"font-weight: {weight};" in css
            assert f"/static/fonts/{filename}" in css

    assert css.count("@font-face") >= 8
    assert css.count("font-display: swap;") >= 8
    assert "unicode-range: U+0100-02BA" in css
    assert "unicode-range: U+0000-00FF" in css
    assert "inter-latin-400.woff2" in base
    assert 'as="font" type="font/woff2" crossorigin' in base
    assert (font_dir / "OFL-Inter.txt").is_file()


def test_workspace_typography_uses_readable_sizes_and_page_title_scale() -> None:
    css = read_project_file("static/css/redesign.css")
    design = read_project_file("static/css/design-system.css")

    assert ".dashboard-intro h1 {\n  font-size: clamp(var(--type-32), 3vw, var(--type-40));" in css
    assert ".hero h1,\n.profile-report-title-row h1" in css
    assert ".dashboard-intro p,\n.hero-copy,\n.matches-heading p" in css
    assert ".profile-feedback-metrics small" in css
    assert ".source-state," in css
    assert ".match-explanation > summary" in css
    assert "--type-12: 0.75rem;" in design
    assert "--type-14: 0.875rem;" in design


def test_inter_preload_and_workspace_print_rules_are_present() -> None:
    base = read_project_file("templates/base.html")
    design = read_project_file("static/css/design-system.css")
    shell = read_project_file("static/css/redesign.css")

    assert 'rel="preload"' in base
    assert 'as="font" type="font/woff2" crossorigin' in base
    assert design.count("font-display: swap;") >= 8
    assert "font-variant-numeric: tabular-nums;" in design
    print_block = shell[shell.rfind("@media print"):]
    for selector in (
        ".topbar",
        ".match-filter-panel",
        ".match-filter-sticky",
        ".skip-link",
        ".search-activity-header-actions",
    ):
        assert selector in print_block
    assert "break-inside: avoid;" in print_block
    assert "page-break-inside: avoid;" in print_block
