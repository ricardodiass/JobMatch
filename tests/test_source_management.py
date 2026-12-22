from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import JobPosting, JobSource, SearchRun
from jobmatch.services.robots_inspector import RobotsInspection
from security_helpers import post_with_csrf


@pytest.fixture
def source_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with test_session() as session:
        source = JobSource(
            name="Test Source",
            access_method="api",
            base_url="https://jobs.example.com/api",
            documentation_url="https://jobs.example.com/docs",
            terms_url="https://jobs.example.com/terms",
            robots_url="https://jobs.example.com/robots.txt",
            robots_target_url="https://jobs.example.com/api/jobs",
            compliance_status="pending_robots_review",
            enabled=False,
        )
        session.add(source)
        session.commit()
        source_id = source.id

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        yield client, test_session, source_id
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_sources_page_renders_review_links_and_collection_metrics(source_client) -> None:
    client, session_factory, source_id = source_client
    collection_time = datetime(2026, 12, 21, 14, 30, tzinfo=UTC)
    with session_factory() as session:
        for index in range(2):
            session.add(
                JobPosting(
                    source_id=source_id,
                    external_id=f"source-opening-{index}",
                    duplicate_fingerprint=f"{index + 1:064x}",
                    title=f"Opportunity {index}",
                    company_name="Example Company",
                    description="A test vacancy.",
                    job_url=f"https://jobs.example.com/{index}",
                )
            )
        session.add(
            SearchRun(
                source_id=source_id,
                triggered_by="manual",
                status="completed",
                started_at=collection_time,
                finished_at=collection_time,
                records_received=2,
            )
        )
        session.commit()

    response = client.get("/sources")
    assert response.status_code == 200
    assert "REDE DE INTEGRAÇÕES" in response.text
    assert "Test Source" in response.text
    assert "Documentação oficial" in response.text
    assert "Termos de Uso" in response.text
    assert "https://jobs.example.com/api/jobs" in response.text
    assert 'data-source-status-tab="all"' in response.text
    assert 'data-source-status-tab="enabled"' in response.text
    assert 'data-source-status-tab="pending"' in response.text
    assert 'data-source-status-tab="blocked"' in response.text
    assert 'data-source-risk-filter' in response.text
    assert 'data-source-status-filter' not in response.text
    assert (
        'aria-label="2 vagas no catálogo. Última coleta em 21/12/2026 às 14:30 UTC."'
        in response.text
    )
    assert 'href="/sources" aria-current="page"' in response.text
    assert "Workspace pessoal" in response.text
    assert "workspace-chevron" not in response.text


def test_inspection_disables_source_when_robots_blocks(
    source_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.enabled = True
        source.compliance_status = "approved"
        source.last_compliance_check_at = datetime.now(UTC)
        session.commit()

    def fake_inspect(**kwargs):
        assert kwargs["target_url"] == "https://jobs.example.com/api/jobs"
        return RobotsInspection(
            status="blocked",
            allowed=False,
            robots_url="https://jobs.example.com/robots.txt",
            target_url="https://jobs.example.com/api/jobs",
            details="robots.txt desautoriza o endpoint.",
            http_status=200,
        )

    monkeypatch.setattr("jobmatch.web.routes.inspect_robots_policy", fake_inspect)
    response = post_with_csrf(client, f"/sources/{source_id}/inspect", follow_redirects=False)
    assert response.status_code == 303

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is False
        assert source.compliance_status == "blocked_by_robots"
        assert source.robots_check_status == "blocked"


def test_source_requires_both_manual_attestations(source_client) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.robots_check_status = "allowed"
        source.robots_checked_at = datetime.now(UTC)
        source.robots_checked_path = source.robots_target_url
        session.commit()

    response = post_with_csrf(client,
        f"/sources/{source_id}/approve",
        data={"documentation_reviewed": "true"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is False
        assert source.compliance_status == "pending_robots_review"


def test_source_approval_requires_same_checked_target(source_client) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.robots_check_status = "allowed"
        source.robots_checked_at = datetime.now(UTC)
        source.robots_checked_path = "https://jobs.example.com/api/not-the-configured-path"
        session.commit()

    response = post_with_csrf(
        client,
        f"/sources/{source_id}/approve",
        data={"documentation_reviewed": "true", "terms_reviewed": "true"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is False


def test_source_enables_only_after_robots_and_manual_review(source_client) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.robots_check_status = "allowed"
        source.robots_checked_at = datetime.now(UTC)
        source.robots_checked_path = source.robots_target_url
        source.robots_check_details = "Endpoint permitido."
        session.commit()

    response = post_with_csrf(
        client,
        f"/sources/{source_id}/approve",
        data={"documentation_reviewed": "true", "terms_reviewed": "true"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is True
        assert source.compliance_status == "approved"
        assert source.last_compliance_check_at is not None
        assert source.terms_reviewed_at is not None


def test_source_can_be_disabled_from_interface(source_client) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.enabled = True
        source.compliance_status = "approved"
        source.last_compliance_check_at = datetime.now(UTC)
        source.robots_check_status = "allowed"
        source.robots_checked_at = datetime.now(UTC)
        source.robots_checked_path = source.robots_target_url
        session.commit()

    response = post_with_csrf(client, f"/sources/{source_id}/disable", follow_redirects=False)
    assert response.status_code == 303

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is False



def test_status_endpoint_robots_review_does_not_disable_feed_source(
    source_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory, source_id = source_client
    status_url = "https://jobicy.com/api/jobs/status"
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.name = "Jobicy"
        source.base_url = "https://jobicy.com/api/jobs"
        source.robots_url = "https://jobicy.com/robots.txt"
        source.status_robots_target_url = status_url
        source.enabled = True
        source.compliance_status = "approved"
        source.last_compliance_check_at = datetime.now(UTC)
        source.terms_reviewed_at = datetime.now(UTC)
        source.robots_check_status = "allowed"
        source.robots_checked_at = datetime.now(UTC)
        source.robots_checked_path = "https://jobicy.com/api/jobs"
        session.commit()

    def fake_inspect(**kwargs):
        assert kwargs["target_url"] == status_url
        return RobotsInspection(
            status="allowed",
            allowed=True,
            robots_url="https://jobicy.com/robots.txt",
            target_url=status_url,
            details="Endpoint de status permitido.",
            http_status=200,
        )

    monkeypatch.setattr("jobmatch.web.routes.inspect_robots_policy", fake_inspect)
    response = post_with_csrf(
        client,
        f"/sources/{source_id}/inspect-status",
        follow_redirects=False,
    )
    assert response.status_code == 303

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is True
        assert source.compliance_status == "approved"
        assert source.robots_checked_path == "https://jobicy.com/api/jobs"
        assert source.status_robots_check_status == "allowed"
        assert source.status_robots_checked_path == status_url


def test_retired_source_cannot_be_approved(source_client) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.enabled = False
        source.compliance_status = "retired"
        source.robots_check_status = "allowed"
        source.robots_checked_at = datetime.now(UTC)
        source.robots_checked_path = source.robots_target_url
        session.commit()

    response = post_with_csrf(client, 
        f"/sources/{source_id}/approve",
        data={"documentation_reviewed": "true", "terms_reviewed": "true"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is False
        assert source.compliance_status == "retired"


def test_ciee_without_official_endpoint_cannot_be_inspected_or_enabled(
    source_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.name = "CIEE"
        source.robots_target_url = ""
        source.enabled = False
        source.compliance_status = "pending_institutional_access"
        session.commit()

    def unexpected_inspection(**kwargs):
        raise AssertionError("Não deve consultar robots.txt sem endpoint oficial.")

    monkeypatch.setattr("jobmatch.web.routes.inspect_robots_policy", unexpected_inspection)

    inspect_response = post_with_csrf(
        client,
        f"/sources/{source_id}/inspect", follow_redirects=False)
    assert inspect_response.status_code == 303
    assert "endpoint" in inspect_response.headers["location"].lower()

    approve_response = post_with_csrf(
        client,
        f"/sources/{source_id}/approve",
        data={"documentation_reviewed": "true", "terms_reviewed": "true"},
        follow_redirects=False,
    )
    assert approve_response.status_code == 303
    assert "endpoint" in approve_response.headers["location"].lower()

    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        assert source.enabled is False
        assert source.compliance_status == "pending_institutional_access"


def test_ciee_source_page_links_to_public_vitrine_without_enabling_collection(
    source_client,
) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.name = "CIEE"
        source.robots_target_url = ""
        source.compliance_status = "pending_institutional_access"
        session.commit()

    response = client.get("/sources")
    assert response.status_code == 200
    assert 'href="https://portal.ciee.org.br/vem/"' in response.text
    assert "Vitrine Pública de Vagas" in response.text
    assert "Vitrine pública disponível" in response.text


def test_ciee_source_page_explains_institutional_access_gate(source_client) -> None:
    client, session_factory, source_id = source_client
    with session_factory() as session:
        source = session.get(JobSource, source_id)
        assert source is not None
        source.name = "CIEE"
        source.robots_target_url = ""
        source.compliance_status = "pending_institutional_access"
        session.commit()

    response = client.get("/sources")
    assert response.status_code == 200
    assert "Vitrine pública disponível" in response.text
    assert "sem convênio com a instituição de ensino" in response.text
    assert "API / FEED PARA IMPORTAÇÃO" in response.text
    assert "Não configurado — consulta disponível no portal externo" in response.text
    assert "Não aplicável sem endpoint de integração" in response.text
    assert "Aguardando liberação institucional" not in response.text
    assert "Aguardando definição do endpoint de consulta" not in response.text
    assert 'action="/sources/' + str(source_id) + '/inspect"' not in response.text


def test_sources_page_renders_accessible_confirmation_dialog(source_client) -> None:
    client, _session_factory, _source_id = source_client

    response = client.get("/sources")

    assert response.status_code == 200
    assert 'data-confirm-dialog hidden' in response.text
    assert 'role="alertdialog"' in response.text
    assert 'aria-modal="true"' in response.text
    assert 'aria-labelledby="confirm-dialog-title"' in response.text
    assert 'data-confirm-cancel' in response.text
    assert 'data-confirm-accept' in response.text



def test_source_directory_uses_compact_identity_and_relative_collection_time() -> None:
    root = Path(__file__).resolve().parents[1]
    template = (root / "templates/sources.html").read_text(encoding="utf-8")
    styles = (root / "static/css/redesign.css").read_text(encoding="utf-8")

    assert "source.name|html_text" in template
    assert "stats.get('posting_count', 0)|number" in template
    assert "stats.get('last_collection_at')|relative_date" in template
    absolute_title = (
        'title="Última coleta em {{ stats.get(\'last_collection_at\').strftime('
        "'%d/%m/%Y às %H:%M') }} UTC\""
    )
    assert absolute_title in template
    assert "grid-template-columns: 32px minmax(170px, 1.25fr)" in styles
    assert "width: 32px;" in styles
    assert "margin-left: auto;" in styles
    assert "grid-template-columns: repeat(2, minmax(6.5rem, 1fr));" in styles
    assert ".source-summary-metrics { display: none !important; }" in styles
    assert ".hero-sources .eyebrow" in styles
