from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import JobApplication, JobPosting, JobSource, Profile
from security_helpers import post_with_csrf


def test_application_routes_save_and_update_private_pipeline() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with test_session() as session:
        profile = Profile(
            github_url="https://github.com/example",
            career_goal="DevOps",
            desired_level="junior",
            work_mode="indiferente",
            locations="Brasília - DF",
            priorities="Linux",
            resume_original_name="cv.pdf",
            resume_stored_name="cv.pdf",
            review_status="approved",
        )
        source = JobSource(
            name="Source",
            access_method="api",
            base_url="https://example.com",
            documentation_url="https://example.com/docs",
            terms_url="https://example.com/terms",
            robots_url="https://example.com/robots.txt",
            robots_target_url="https://example.com/api/jobs",
            compliance_status="pending_robots_review",
            enabled=False,
        )
        session.add_all([profile, source])
        session.flush()
        posting = JobPosting(
            source_id=source.id,
            external_id="opening-1",
            duplicate_fingerprint="a" * 64,
            title="Analista de Infraestrutura Júnior",
            company_name="Empresa Exemplo",
            description="Vaga de infraestrutura.",
            job_url="https://example.com/jobs/1",
            application_url="https://example.com/jobs/1/apply",
            location_label="Brasília - DF",
            locations=["Brasília - DF"],
            work_mode="hibrido",
            level="junior",
            technologies=["Linux", "Docker"],
        )
        session.add(posting)
        session.commit()
        posting_id = posting.id

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            initial = client.get("/applications")
            saved = post_with_csrf(
                client,
                f"/applications/{posting_id}/save",
                follow_redirects=True,
            )
            ajax_saved = post_with_csrf(
                client,
                f"/applications/{posting_id}/save",
                headers={
                    "Accept": "text/html",
                    "X-Requested-With": "XMLHttpRequest",
                },
                follow_redirects=False,
            )
            updated = post_with_csrf(
                client,
                "/applications/1/update",
                data={
                    "status": "interview",
                    "notes": "Entrevista técnica marcada para sexta-feira.",
                },
                follow_redirects=True,
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert initial.status_code == 200
    assert 'class="applications-empty-state"' in initial.text
    assert "Sua próxima candidatura começa com uma vaga salva" in initial.text
    assert "Prévia do fluxo de acompanhamento" in initial.text
    assert "Exemplo ilustrativo · nenhum processo cadastrado" in initial.text
    assert 'class="applications-kanban-preview"' in initial.text
    assert "Salva" in initial.text
    assert "Candidatado" in initial.text
    assert "Entrevista" in initial.text
    assert "Oferta" in initial.text
    assert 'class="applications-empty-steps"' not in initial.text
    assert 'class="empty-match-state"' not in initial.text
    assert saved.status_code == 200
    assert "Oportunidade adicionada à sua jornada." in saved.text
    assert ajax_saved.status_code == 303
    assert ajax_saved.headers["location"].startswith("/dashboard?application_save_message=")
    assert "Analista de Infraestrutura Júnior" in saved.text
    assert 'data-application-board' in saved.text
    assert (
        'data-application-card data-application-id="1" data-application-status="interested"'
        in saved.text
    )
    assert 'data-application-update-form' in saved.text
    assert 'draggable="true"' in saved.text
    for status in (
        "interested",
        "preparing",
        "applied",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
    ):
        assert f'data-application-column="{status}"' in saved.text
        assert f'data-application-dropzone="{status}"' in saved.text
    assert updated.status_code == 200
    assert "Acompanhamento atualizado." in updated.text
    assert "Entrevista" in updated.text
    assert "Entrevista técnica marcada para sexta-feira." in updated.text
    assert "Candidatado" in updated.text or "Candidatura registrada em" in updated.text

    with test_session() as session:
        application = session.scalar(select(JobApplication))
        assert application is not None
        assert application.status == "interview"
        assert application.notes == "Entrevista técnica marcada para sexta-feira."
        assert application.applied_at is not None
    engine.dispose()


def test_application_kanban_exposes_drag_and_keyboard_controls() -> None:
    project_root = Path(__file__).resolve().parents[1]
    template = (project_root / "templates/applications.html").read_text(encoding="utf-8")
    script = (project_root / "static/js/app.js").read_text(encoding="utf-8")
    css = (project_root / "static/css/styles.css").read_text(encoding="utf-8")

    assert 'draggable="true"' in template
    assert 'data-application-drag-handle' in template
    assert 'data-application-update-form' in template
    assert 'form.requestSubmit()' in script
    assert 'addEventListener("dragstart"' in script
    assert 'addEventListener("dragover"' in script
    assert 'addEventListener("drop"' in script
    assert '"ArrowLeft"' in script
    assert '"ArrowRight"' in script
    assert '$("[data-application-dropzone].is-drop-target")' in script
    assert "hasUnsavedApplicationEdits(form)" in script
    assert "Salve ou descarte as alterações em Editar detalhes" in script
    assert "is-drop-target" in css
