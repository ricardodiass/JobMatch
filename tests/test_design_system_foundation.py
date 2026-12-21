from pathlib import Path


def read_project_file(relative_path: str) -> str:
    root = Path(__file__).resolve().parents[1]
    return (root / relative_path).read_text(encoding="utf-8")


def test_design_tokens_define_both_themes_and_required_scales() -> None:
    css = read_project_file("static/css/design-system.css")

    assert ':root[data-theme="light"]' in css
    assert "--neutral-0:" in css
    assert "--neutral-1000:" in css
    assert "--brand-600:" in css
    assert "--success-bg:" in css
    assert "--attention-bg:" in css
    assert "--error-bg:" in css
    assert "--info-bg:" in css
    for token in ("--type-12:", "--type-13:", "--type-14:", "--type-16:"):
        assert token in css
    for token in ("--type-20:", "--type-24:", "--type-32:", "--type-40:"):
        assert token in css
    for token in ("--radius-8:", "--radius-12:", "--radius-16:", "--radius-pill:"):
        assert token in css
    assert "--container-max: 80rem;" in css
    assert "font-variant-numeric: tabular-nums" in css
    assert "font-style: normal;" in css


def test_foundation_components_use_tokens_and_opaque_surfaces() -> None:
    css = read_project_file("static/css/design-system.css")

    assert ".button-primary" in css
    assert ".button-secondary" in css
    assert ".button-ghost" in css
    assert ".button-icon" in css
    assert ".ds-select-trigger" in css
    assert ".chip-neutral" in css
    assert ".chip-success" in css
    assert ".chip-attention" in css
    assert ".chip-error" in css
    assert ".chip-info" in css
    assert ".chip-skill" in css
    assert ".segmented-control" in css
    assert "[data-tooltip]::after" in css
    assert ".skeleton" in css
    assert "background: var(--surface-1);" in css
    assert "backdrop-filter: none;" in css


def test_all_template_selects_are_progressively_enhanced() -> None:
    script = read_project_file("static/js/design-system.js")
    base = read_project_file("templates/base.html")
    project_root = Path(__file__).resolve().parents[1]
    template_paths = (project_root / "templates").rglob("*.html")
    select_count = sum(
        template.read_text(encoding="utf-8").count("<select")
        for template in template_paths
    )

    assert select_count == 12
    assert 'const SELECTOR = "select:not([multiple]):not([data-native-select])";' in script
    assert "enhanceSelects();" in script
    assert 'setAttribute("role", "combobox")' in script
    assert 'setAttribute("role", "listbox")' in script
    assert 'setAttribute("role", "option")' in script
    assert "jobmatch:sync" in script
    assert "/css/design-system.css" in base
    assert "/js/design-system.js" in base


def test_live_dom_updates_preserve_custom_select_widgets() -> None:
    app_script = read_project_file("static/js/app.js")
    component_script = read_project_file("static/js/design-system.js")

    assert 'node.hasAttribute("data-ui-preserve")' in app_script
    assert "syncSelectUI(owner)" in app_script
    assert "enhanceSelects(currentMain)" in app_script
    assert 'window.JobMatchUI = Object.assign' in component_script
