from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_project_file(relative_path: str) -> str:
    return (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")


def test_application_kanban_has_all_existing_pipeline_stages() -> None:
    template = read_project_file("templates/applications.html")
    route = read_project_file("src/jobmatch/web/routes.py")

    for status in (
        "interested",
        "preparing",
        "applied",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
    ):
        assert 'data-application-column="{{ status }}"' in template
        assert 'data-application-dropzone="{{ status }}"' in template
    assert 'name="status"' in template
    assert 'data-application-update-form' in template
    assert '"/applications/{application_id}/update"' in route


def test_application_kanban_persists_drag_and_keyboard_moves_through_existing_form() -> None:
    template = read_project_file("templates/applications.html")
    script = read_project_file("static/js/app.js")
    css = read_project_file("static/css/styles.css")

    assert 'draggable="true"' in template
    assert 'data-application-drag-handle' in template
    assert 'form.requestSubmit()' in script
    assert 'addEventListener("dragstart"' in script
    assert 'addEventListener("dragover"' in script
    assert 'addEventListener("drop"' in script
    assert '"ArrowLeft"' in script
    assert '"ArrowRight"' in script
    assert "is-drop-target" in css
