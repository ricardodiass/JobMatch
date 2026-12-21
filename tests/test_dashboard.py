from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.config import settings
from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import (
    AutomationSettings,
    JobMatchResult,
    JobPosting,
    JobSource,
    Profile,
    SearchBatch,
    SearchRun,
)
from jobmatch.web.routes import _posting_freshness_metadata


def test_dashboard_page_renders() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with test_session() as session:
        session.add(
            JobSource(
                name="Jobicy",
                access_method="api",
                base_url="https://jobicy.com/api/jobs",
                documentation_url="https://jobicy.com/jobs-rss-feed",
                terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
                robots_url="https://jobicy.com/robots.txt",
                robots_target_url="https://jobicy.com/api/jobs",
                status_robots_target_url="https://jobicy.com/api/jobs/status",
                risk_level="medium",
                compliance_status="pending_robots_review",
                enabled=False,
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard")
            favicon = client.get("/static/favicon.ico")
            favicon_svg = client.get("/static/favicon.svg")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    theme_bootstrap_position = response.text.index('id="theme-bootstrap"')
    stylesheet_position = response.text.index('rel="stylesheet"')
    app_script_position = response.text.index("static/js/app.js")
    assert theme_bootstrap_position < stylesheet_position < app_script_position
    assert 'localStorage.getItem("jobmatch.theme")' in response.text
    assert 'document.documentElement.dataset.theme = theme;' in response.text
    assert favicon.status_code == 200
    assert favicon_svg.status_code == 200
    assert "<svg" in favicon_svg.text
    assert "Encontre o que combina" in response.text
    assert "Oportunidades compatíveis" in response.text
    assert "Pesquisas recentes" in response.text
    assert "Suas pesquisas aparecerão aqui" in response.text
    assert "CHECKLIST DE CONFIGURAÇÃO" in response.text
    assert "search-status-row-refined" in response.text
    assert "BUSCA MANUAL" in response.text
    assert "Pesquisa automática" in response.text
    assert "automation-prerequisite-card" in response.text
    assert "Configurar perfil" in response.text
    assert "PRÉ-REQUISITO PENDENTE" in response.text
    assert "Pesquisar oportunidades" in response.text
    assert "Fonte não habilitada" in response.text
    assert "Navegação principal" in response.text
    assert "De onde vêm" in response.text
    assert "AMBIENTE LOCAL" in response.text
    assert 'id="app-sidebar"' in response.text
    assert "data-match-search" in response.text
    assert 'id="match-search"' in response.text
    assert "⌘" in response.text
    assert "Ainda não há oportunidades para comparar" in response.text


def test_dashboard_renders_real_match_card_and_skills(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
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
            career_goal="Backend",
            desired_level="junior",
            work_mode="remoto",
            locations="Brasília - DF",
            priorities="",
            resume_original_name="cv.pdf",
            resume_stored_name="resume-test.pdf",
            review_status="approved",
        )
        source = JobSource(
            name="We Work Remotely",
            access_method="rss",
            base_url="https://weworkremotely.com",
            documentation_url="https://weworkremotely.com/remote-job-rss-feed",
            terms_url="https://weworkremotely.com/terms-and-conditions",
            robots_url="https://weworkremotely.com/robots.txt",
            robots_target_url=(
                "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss"
            ),
            compliance_status="pending_robots_review",
            attribution_text="We Work Remotely",
            enabled=False,
        )
        session.add_all([profile, source])
        session.flush()

        posting = JobPosting(
            source_id=source.id,
            external_id="backend-001",
            duplicate_fingerprint="a" * 64,
            title="Desenvolvedor Backend Júnior",
            company_name="Example Tech",
            description="Vaga de backend.",
            job_url="https://weworkremotely.com/remote-jobs/backend-001",
            application_url="https://weworkremotely.com/remote-jobs/backend-001",
            location_label="Brasília - DF",
            work_mode="remoto",
            level="junior",
            salary_min=Decimal("3000"),
            salary_max=Decimal("4500"),
            salary_currency="BRL",
            technologies=["Python", "FastAPI"],
            activities=["Desenvolvimento de APIs"],
            education_requirements=[],
            availability_status="active",
            last_verified_at=datetime(2026, 12, 16, 20, 0, tzinfo=UTC),
            availability_evidence="Jobicy status API returned active.",
            recruiter_signal_status="unknown",
        )
        session.add(posting)
        session.flush()

        session.add(
            JobMatchResult(
                profile_id=profile.id,
                job_posting_id=posting.id,
                score=Decimal("91.00"),
                criterion_scores={
                    "metadata": {"data_coverage": 80},
                    "technologies": {"available": True, "score": 92},
                },
                requirements_met=[
                    "Python",
                    "FastAPI",
                    "Linux",
                    "Docker",
                    "PostgreSQL",
                    "Ansible",
                ],
                requirements_missing=["Kubernetes"],
                activity_keywords_matched=[],
                activity_keywords_missing=[],
                explanation="O perfil atende aos principais requisitos técnicos.",
            )
        )

        for index in range(1, 26):
            extra_posting = JobPosting(
                source_id=source.id,
                external_id=f"backend-extra-{index}",
                duplicate_fingerprint=f"{index:064x}",
                title=f"Backend Engineer {index}",
                company_name="Example Tech",
                description="Backend vacancy for pagination coverage.",
                job_url=f"https://weworkremotely.com/remote-jobs/backend-extra-{index}",
                application_url=f"https://weworkremotely.com/remote-jobs/backend-extra-{index}",
                location_label="Brasil",
                work_mode="remoto",
                level="junior",
                technologies=["Python"],
                activities=["Backend"],
                education_requirements=[],
                availability_status="unknown",
                recruiter_signal_status="unknown",
            )
            session.add(extra_posting)
            session.flush()
            session.add(
                JobMatchResult(
                    profile_id=profile.id,
                    job_posting_id=extra_posting.id,
                    score=Decimal("70.00") - Decimal(index) / Decimal("100"),
                    criterion_scores={},
                    requirements_met=["Python"],
                    requirements_missing=[],
                    activity_keywords_matched=[],
                    activity_keywords_missing=[],
                    explanation="Additional backend test vacancy.",
                )
            )
        analyst_posting = JobPosting(
            source_id=source.id,
            external_id="global-search-analyst",
            duplicate_fingerprint="f" * 64,
            title="Analista de Dados",
            company_name="Analytics Tech",
            description="Oportunidade para análise de dados e indicadores.",
            job_url="https://weworkremotely.com/remote-jobs/global-search-analyst",
            application_url="https://weworkremotely.com/remote-jobs/global-search-analyst",
            location_label="Brasil",
            work_mode="remoto",
            level="junior",
            technologies=["SQL", "Power BI"],
            activities=["Análise de dados"],
            education_requirements=[],
            availability_status="unknown",
            recruiter_signal_status="unknown",
        )
        session.add(analyst_posting)
        session.flush()
        session.add(
            JobMatchResult(
                profile_id=profile.id,
                job_posting_id=analyst_posting.id,
                score=Decimal("55.00"),
                criterion_scores={},
                requirements_met=["SQL"],
                requirements_missing=["Power BI"],
                activity_keywords_matched=[],
                activity_keywords_missing=[],
                explanation="Data analysis vacancy for global search coverage.",
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard")
            score_response = client.get("/dashboard?sort=score")
            page_two_response = client.get("/dashboard?sort=score&page=2")
            global_search_response = client.get("/dashboard?q=Analista")
            technology_search_response = client.get("/dashboard?q=Power%20BI")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert 'data-match-level="excellent"' in response.text
    assert "PLANO DE EVOLUÇÃO" in response.text
    assert "Kubernetes · 1 vaga(s)" in response.text
    assert 'data-match-job-level="junior"' in response.text
    assert 'data-match-work-mode="remoto"' in response.text
    assert 'data-match-currency="BRL"' in response.text
    assert 'data-match-job-level-filter' in response.text
    assert 'data-match-mode-filter' in response.text
    assert 'data-match-city-filter' in response.text
    assert 'data-match-salary-min-filter' in response.text
    assert 'data-match-salary-max-filter' in response.text
    assert 'data-reset-all-match-filters' in response.text
    assert 'aria-label="Compatibilidade de 91.0 por cento"' in response.text
    assert 'data-sort="score" data-preserve-scroll' in response.text
    assert 'aria-current="page"' in response.text
    assert 'data-sort="recent" data-preserve-scroll' in response.text
    assert 'data-sort="score"' in response.text
    assert 'data-sort="published"' in response.text
    assert response.text.count("data-preserve-scroll") == 3
    assert 'class="pagination pagination-numbered"' in response.text
    assert 'aria-current="page" aria-label="Página 1, atual"' in response.text
    assert 'aria-label="Página 2"' in response.text
    pagination_markup = response.text[
        response.text.index('class="pagination pagination-numbered"'):
        response.text.index('class="pagination pagination-numbered"') + 5000
    ]
    assert 'href="/dashboard?page=2' in pagination_markup
    assert "#matches" in pagination_markup
    assert 'class="match-load-more-wrap"' not in response.text
    sort_toolbar = response.text[
        response.text.index('class="match-sort-options"'):response.text.index('class="match-list"')
    ]
    assert "#matches" not in sort_toolbar
    assert "ORDENAR POR" in response.text
    assert "match-timing-details" in response.text
    assert "match-save-button" in response.text
    assert "match-recency-pill" in response.text
    assert "Melhores matches" in response.text
    assert "SELEÇÃO PARA VOCÊ" in response.text
    assert "+2" in response.text
    assert "match-criterion-meter" in response.text
    assert score_response.status_code == 200
    assert 'data-sort="score" data-preserve-scroll' in score_response.text
    assert 'aria-current="page"' in score_response.text
    assert "Desenvolvedor Backend Júnior" in response.text
    assert "Python" in response.text
    assert "Kubernetes" in response.text
    assert "Ver candidatura" in response.text
    assert "Status confirmado: ativa" in response.text
    assert "Verificada em 16/12/2026" in response.text
    assert "https://weworkremotely.com/remote-jobs/backend-001" in response.text
    assert "We Work Remotely · anúncio original" in response.text
    assert "Crédito: We Work Remotely" in response.text
    assert response.text.count('data-match-card') == 25
    assert page_two_response.status_code == 200
    assert 'aria-current="page" aria-label="Página 2, atual"' in page_two_response.text
    assert "Backend Engineer 25" in page_two_response.text
    assert global_search_response.status_code == 200
    assert "Analista de Dados" in global_search_response.text
    assert 'value="Analista"' in global_search_response.text
    assert "1 oportunidade(s) encontrada(s) em todas as páginas" in global_search_response.text
    assert global_search_response.text.count('data-match-card') == 1
    assert technology_search_response.status_code == 200
    assert "Analista de Dados" in technology_search_response.text
    assert technology_search_response.text.count('data-match-card') == 1
    assert 'data-match-search-filter' in response.text
    assert 'data-match-view="grid"' in response.text
    assert 'data-match-view="list"' in response.text
    assert 'data-active-match-filters hidden' in response.text
    assert 'data-match-filter-result-count' in response.text
    assert 'data-more-match-filters' in response.text
    assert 'data-match-load-more' not in response.text
    assert "Ver mais vagas" not in response.text


def test_dashboard_offers_all_approved_sources_option() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    checked_at = datetime.now(UTC)

    with test_session() as session:
        profile = Profile(
            github_url="https://github.com/example",
            career_goal="DevOps",
            desired_level="junior",
            work_mode="indiferente",
            locations="Brasília - DF",
            priorities="",
            resume_original_name="cv.pdf",
            resume_stored_name="resume.pdf",
            review_status="approved",
        )
        session.add(profile)
        for name, method, base_url, target in [
            (
                "Jobicy",
                "api",
                "https://jobicy.com",
                "https://jobicy.com/api/jobs",
            ),
            (
                "Remote OK",
                "api",
                "https://remoteok.com",
                "https://remoteok.com/api",
            ),
            (
                "We Work Remotely",
                "rss",
                "https://weworkremotely.com",
                "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
            ),
        ]:
            session.add(
                JobSource(
                    name=name,
                    access_method=method,
                    base_url=base_url,
                    documentation_url=f"{base_url}/docs",
                    terms_url=f"{base_url}/terms",
                    robots_url=f"{base_url}/robots.txt",
                    robots_target_url=target,
                    robots_check_status="allowed",
                    robots_checked_at=checked_at,
                    robots_checked_path=target,
                    terms_reviewed_at=checked_at,
                    last_compliance_check_at=checked_at,
                    compliance_status=(
                        "pending_robots_review" if name == "Jobicy" else "approved"
                    ),
                    enabled=name != "Jobicy",
                )
            )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert "Todas as fontes aprovadas" in response.text
    assert "FONTES NÃO LIBERADAS" not in response.text
    assert "Nenhuma fonte integrada está pronta" not in response.text
    assert 'value="__all__"' in response.text
    assert 'data-manual-search-form' in response.text
    assert 'data-search-primary' in response.text
    assert 'name="location"' in response.text
    assert 'name="work_mode"' in response.text
    assert 'name="level"' in response.text
    assert 'name="job_type"' in response.text
    assert "Refinar resultados" in response.text
    assert "Como a busca funciona e de onde vêm os resultados" in response.text


def test_failed_search_batch_does_not_show_unrelated_old_matches() -> None:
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
            priorities="",
            resume_original_name="cv.pdf",
            resume_stored_name="resume.pdf",
            review_status="approved",
        )
        source = JobSource(
            name="Historical Source",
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
            external_id="historical-opening",
            duplicate_fingerprint="b" * 64,
            title="Historical vacancy that must not appear",
            company_name="Old Company",
            description="Old stored result.",
            job_url="https://example.com/jobs/old",
            application_url="https://example.com/jobs/old",
            technologies=["Python"],
            availability_status="unknown",
        )
        session.add(posting)
        session.flush()
        session.add(
            JobMatchResult(
                profile_id=profile.id,
                job_posting_id=posting.id,
                score=Decimal("90"),
                criterion_scores={},
                requirements_met=["Python"],
                requirements_missing=[],
                activity_keywords_matched=[],
                activity_keywords_missing=[],
                explanation="Historical match.",
            )
        )
        batch = SearchBatch(
            triggered_by="manual",
            status="failed",
            query_parameters={"source_name": "__all__", "tag": "python"},
            source_names=["Jobicy", "Remote OK"],
            successful_source_names=[],
            failures=[
                {"source": "Jobicy", "message": "Unavailable"},
                {"source": "Remote OK", "message": "Unavailable"},
            ],
            search_run_ids=[],
        )
        session.add(batch)
        session.commit()
        batch_id = batch.id

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get(f"/dashboard?search_batch_id={batch_id}")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert "Nenhuma fonte concluiu a busca" in response.text
    assert "Historical vacancy that must not appear" not in response.text
    assert "Jobicy: Unavailable" in response.text


def test_dashboard_live_overview_refreshes_search_and_availability_metrics() -> None:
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
            work_mode="remoto",
            locations="Brasília - DF",
            priorities="Python Linux",
            resume_original_name="cv.pdf",
            resume_stored_name="cv.pdf",
            review_status="approved",
        )
        source = JobSource(
            name="Jobicy",
            access_method="api",
            base_url="https://jobicy.com/api/jobs",
            documentation_url="https://jobicy.com/jobs-rss-feed",
            terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
            robots_url="https://jobicy.com/robots.txt",
            robots_target_url="https://jobicy.com/api/jobs",
            status_robots_target_url="https://jobicy.com/api/jobs/status",
            compliance_status="pending_robots_review",
            enabled=False,
        )
        session.add_all([profile, source])
        session.flush()

        for index, status in enumerate(["active", "closed", "unknown"], start=1):
            posting = JobPosting(
                source_id=source.id,
                external_id=f"live-{index}",
                duplicate_fingerprint=(str(index) * 64)[:64],
                title=f"DevOps Engineer {index}",
                company_name="Example",
                description="Job description",
                job_url=f"https://jobicy.com/jobs/{index}",
                availability_status=status,
                raw_payload={},
            )
            session.add(posting)
            session.flush()
            session.add(
                JobMatchResult(
                    profile_id=profile.id,
                    job_posting_id=posting.id,
                    score=(
                        Decimal("91")
                        if index == 1
                        else Decimal("86")
                        if index == 2
                        else Decimal("70")
                    ),
                    criterion_scores={},
                    requirements_met=["Python"],
                    requirements_missing=[],
                    activity_keywords_matched=[],
                    activity_keywords_missing=[],
                    explanation="Live dashboard test match.",
                )
            )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            dashboard = client.get("/dashboard")
            assert dashboard.status_code == 200
            assert 'data-sort="score" data-preserve-scroll' in dashboard.text
            assert 'aria-current="page"' in dashboard.text
            featured = dashboard.text[
                dashboard.text.index('class="featured-match-grid"'):
                dashboard.text.index('class="match-toolbar"')
            ]
            assert "DevOps Engineer 1" in featured
            assert "DevOps Engineer 3" in featured
            assert "DevOps Engineer 2" not in featured
            complete_list = dashboard.text[
                dashboard.text.index('class="match-list"'):
                dashboard.text.index('class="filter-empty"')
            ]
            assert complete_list.index("DevOps Engineer 1") < complete_list.index(
                "DevOps Engineer 2"
            ) < complete_list.index("DevOps Engineer 3")

            first = client.get("/dashboard/live-overview")
            assert first.status_code == 200
            assert first.headers["cache-control"] == "no-store, max-age=0"
            assert 'id="dashboard-kpis-live"' in first.text
            assert 'id="dashboard-availability-live"' in first.text
            assert 'data-dashboard-metric="postings">3<' in first.text
            assert 'data-dashboard-metric="matches">3<' in first.text
            assert 'data-dashboard-metric="strong-matches">2<' in first.text
            assert 'data-availability-status="active">1<' in first.text
            assert 'data-availability-status="closed">1<' in first.text
            assert 'data-availability-status="unknown">1<' in first.text

            with test_session() as session:
                first_posting = session.query(JobPosting).filter_by(external_id="live-1").one()
                first_posting.availability_status = "closed"
                profile = session.query(Profile).one()
                source = session.query(JobSource).filter_by(name="Jobicy").one()
                new_posting = JobPosting(
                    source_id=source.id,
                    external_id="live-4",
                    duplicate_fingerprint="4" * 64,
                    title="DevOps Engineer 4",
                    company_name="Example",
                    description="New job description",
                    job_url="https://jobicy.com/jobs/4",
                    availability_status="unknown",
                    raw_payload={},
                )
                session.add(new_posting)
                session.flush()
                session.add(
                    JobMatchResult(
                        profile_id=profile.id,
                        job_posting_id=new_posting.id,
                        score=Decimal("95"),
                        criterion_scores={},
                        requirements_met=["Python", "Linux"],
                        requirements_missing=[],
                        activity_keywords_matched=[],
                        activity_keywords_missing=[],
                        explanation="New live dashboard test match.",
                    )
                )
                session.commit()

            second = client.get("/dashboard/live-overview")
            assert second.status_code == 200
            assert 'data-dashboard-metric="postings">4<' in second.text
            assert 'data-dashboard-metric="matches">4<' in second.text
            assert 'data-dashboard-metric="strong-matches">3<' in second.text
            assert 'data-availability-status="active">0<' in second.text
            assert 'data-availability-status="closed">2<' in second.text
            assert 'data-availability-status="unknown">2<' in second.text
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()



def test_dashboard_recalculates_legacy_matches_with_new_model(
    tmp_path,
    monkeypatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "profile_status": "approved",
                "personal": {},
                "preferences": {
                    "career_goal": "DevOps e infraestrutura",
                    "desired_level": "junior",
                    "work_mode": "remoto",
                    "locations": ["Brasília - DF"],
                },
                "skills": [
                    {"name": "Kubernetes", "classification": "declarada"}
                ],
                "education": [],
                "experience": ["Administração de infraestrutura Linux"],
                "github": {"repositories": []},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    with test_session() as session:
        profile = Profile(
            github_url="https://github.com/example",
            career_goal="DevOps e infraestrutura",
            desired_level="junior",
            work_mode="remoto",
            locations="Brasília - DF",
            priorities="Linux",
            resume_original_name="cv.pdf",
            resume_stored_name="resume.pdf",
            review_status="approved",
        )
        source = JobSource(
            name="Test source",
            access_method="api",
            base_url="https://example.com",
            documentation_url="https://example.com/docs",
            terms_url="https://example.com/terms",
            robots_url="https://example.com/robots.txt",
            compliance_status="pending_review",
            enabled=False,
        )
        session.add_all([profile, source])
        session.flush()
        posting = JobPosting(
            source_id=source.id,
            external_id="legacy-devops-1",
            duplicate_fingerprint="b" * 64,
            title="DevOps Engineer",
            company_name="Example",
            description="Manage Linux infrastructure and Kubernetes workloads.",
            job_url="https://example.com/jobs/devops-1",
            technologies=["Kubernetes"],
            activities=["monitoring infrastructure"],
            level="junior",
            work_mode="remoto",
            locations=["Brazil"],
            education_requirements=[],
        )
        session.add(posting)
        session.flush()
        session.add(
            JobMatchResult(
                profile_id=profile.id,
                job_posting_id=posting.id,
                score=Decimal("25.00"),
                criterion_scores={
                    "technologies": {
                        "score": 25,
                        "weight": 35,
                        "available": True,
                    },
                    "metadata": {
                        "data_coverage": 35,
                        "available_weight": 35,
                        "total_weight": 100,
                        "version": 2,
                    },
                },
                requirements_met=["Kubernetes"],
                requirements_missing=[],
                activity_keywords_matched=[],
                activity_keywords_missing=[],
                explanation="Legacy compatibility.",
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard")

        assert response.status_code == 200
        assert "Atualizamos automaticamente a compatibilidade de 1 vaga" in response.text
        assert "Objetivo profissional" in response.text

        with test_session() as session:
            stored = session.query(JobMatchResult).one()
            role_alignment = stored.criterion_scores["role_alignment"]
            assert stored.criterion_scores["metadata"]["version"] == 3
            assert role_alignment["available"] is True
            assert role_alignment["score"] == 100.0
            assert role_alignment["matched"] == ["devops", "infrastructure"]
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_dashboard_search_form_explains_boolean_query_semantics(
    tmp_path,
    monkeypatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    checked_at = datetime.now(UTC)

    with test_session() as session:
        session.add(
            Profile(
                github_url="https://github.com/example",
                career_goal="DevOps",
                desired_level="junior",
                work_mode="remoto",
                locations="Brasília - DF",
                priorities="Linux",
                resume_original_name="cv.pdf",
                resume_stored_name="resume.pdf",
                review_status="approved",
            )
        )
        session.add(
            JobSource(
                name="Jobicy",
                access_method="api",
                base_url="https://jobicy.com/api/jobs",
                documentation_url="https://jobicy.com/jobs-rss-feed",
                terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
                robots_url="https://jobicy.com/robots.txt",
                robots_target_url="https://jobicy.com/api/jobs",
                robots_check_status="allowed",
                robots_checked_at=checked_at,
                robots_checked_path="https://jobicy.com/api/jobs",
                terms_reviewed_at=checked_at,
                last_compliance_check_at=checked_at,
                compliance_status="approved",
                enabled=True,
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert "data-automation-form" in response.text
    assert "Espaço exige todos os termos" in response.text
    assert "python devops" in response.text
    assert "python, devops" in response.text


def test_dashboard_availability_panel_shows_next_automatic_check_countdown() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    checked_at = datetime.now(UTC) - timedelta(hours=23, minutes=15)

    with test_session() as session:
        session.add(
            AutomationSettings(
                id=1,
                availability_auto_enabled=True,
                last_availability_check_at=checked_at,
                availability_last_run_status="completed",
            )
        )
        session.add(
            JobSource(
                name="Jobicy",
                access_method="api",
                base_url="https://jobicy.com/api/jobs",
                documentation_url="https://jobicy.com/jobs-rss-feed",
                terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
                robots_url="https://jobicy.com/robots.txt",
                robots_target_url="https://jobicy.com/api/jobs",
                robots_check_status="allowed",
                robots_checked_at=checked_at,
                robots_checked_path="https://jobicy.com/api/jobs",
                status_robots_target_url="https://jobicy.com/api/jobs/status",
                status_robots_check_status="allowed",
                status_robots_checked_at=checked_at,
                status_robots_checked_path="https://jobicy.com/api/jobs/status",
                terms_reviewed_at=checked_at,
                last_compliance_check_at=checked_at,
                compliance_status="approved",
                enabled=True,
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard/live-overview")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    expected_next_check = (checked_at + timedelta(hours=24)).isoformat(timespec="seconds")
    assert response.status_code == 200
    assert "data-availability-countdown" in response.text
    assert f'data-next-check-at="{expected_next_check}"' in response.text
    assert 'data-automation-enabled="true"' in response.text
    assert "Próxima janela automática em" in response.text


def test_dashboard_javascript_keeps_match_load_more_and_countdown_initialization() -> None:
    with TestClient(app) as client:
        response = client.get("/static/js/app.js")

    assert response.status_code == 200
    assert '$$("[data-availability-countdown]").forEach(element => {' in response.text
    assert '$$("[data-step-next]").forEach' in response.text
    assert '$$("button[type=\'submit\']", automationForm).forEach' in response.text
    assert '$$("[data-search-countdown]").forEach' in response.text
    assert "updateSearchCountdowns();" in response.text
    assert 'activeFilterChips?.addEventListener("click"' in response.text
    assert 'renderActiveMatchFilters(activeFilters)' in response.text
    assert 'data-match-search-filter' in response.text
    assert 'matchViewButtons.forEach(button =>' in response.text
    assert 'matchList.classList.toggle("is-compact", view === "list")' in response.text
    assert 'selectedCurrency !== "BRL"' in response.text
    assert 'pagination-numbered' not in response.text
    assert "updateAvailabilityCountdowns();" in response.text


def test_dashboard_automatic_search_countdown_uses_one_hour_interval(
    tmp_path: Path,
    monkeypatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    checked_at = datetime.now(UTC) - timedelta(minutes=30)
    private_storage = tmp_path / "private"
    private_storage.mkdir()
    (private_storage / "profile.yaml").write_text(
        "profile_status: approved\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "storage_dir", private_storage)

    with test_session() as session:
        session.add(
            Profile(
                github_url="https://github.com/example",
                career_goal="DevOps",
                desired_level="junior",
                work_mode="remoto",
                locations="Brasília - DF",
                priorities="Linux Python",
                resume_original_name="cv.pdf",
                resume_stored_name="resume.pdf",
                review_status="approved",
            )
        )
        session.add(
            JobSource(
                name="Jobicy",
                access_method="api",
                base_url="https://jobicy.com/api/jobs",
                documentation_url="https://jobicy.com/jobs-rss-feed",
                terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
                robots_url="https://jobicy.com/robots.txt",
                robots_target_url="https://jobicy.com/api/jobs",
                robots_check_status="allowed",
                robots_checked_at=checked_at,
                robots_checked_path="https://jobicy.com/api/jobs",
                terms_reviewed_at=checked_at,
                last_compliance_check_at=checked_at,
                compliance_status="approved",
                enabled=True,
            )
        )
        session.add(
            AutomationSettings(
                id=1,
                enabled=True,
                last_run_at=checked_at,
                last_run_status="completed",
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard/live-overview")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    expected_next_run = (checked_at + timedelta(hours=1)).isoformat(timespec="seconds")
    assert response.status_code == 200
    assert "data-search-countdown" in response.text
    assert f'data-next-check-at="{expected_next_run}"' in response.text
    assert 'data-automation-enabled="true"' in response.text
    assert "Próxima pesquisa automática em" in response.text


def test_automation_profile_prerequisite_notice_links_to_review() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with test_session() as session:
        session.add(
            Profile(
                github_url="https://github.com/example",
                career_goal="DevOps",
                desired_level="junior",
                work_mode="remoto",
                locations="Brasília - DF",
                priorities="Linux Python",
                resume_original_name="cv.pdf",
                resume_stored_name="resume-review.pdf",
                review_status="awaiting_review",
            )
        )
        session.add(
            AutomationSettings(
                id=1,
                enabled=True,
                last_run_status="blocked",
                last_run_summary="Perfil profissional ainda não aprovado.",
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert "Perfil profissional ainda não aprovado" in response.text
    assert "PRÉ-REQUISITO PENDENTE" in response.text
    assert 'href="/profile/review"' in response.text
    assert "Enquanto isso, nenhum novo ciclo será executado." in response.text
    assert (
        "Aprove seu perfil profissional para habilitar a pesquisa automática." not in response.text
    )
    assert "automation-summary" not in response.text


def test_dashboard_clears_stale_unapproved_profile_block_after_profile_approval(
    tmp_path: Path,
    monkeypatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    checked_at = datetime.now(UTC)
    private_storage = tmp_path / "private"
    private_storage.mkdir()
    (private_storage / "profile.yaml").write_text(
        "profile_status: approved\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "storage_dir", private_storage)

    with test_session() as session:
        session.add(
            Profile(
                github_url="https://github.com/example",
                career_goal="DevOps",
                desired_level="junior",
                work_mode="remoto",
                locations="Brasília - DF",
                priorities="Linux Python",
                resume_original_name="cv.pdf",
                resume_stored_name="resume-approved.pdf",
                review_status="approved",
            )
        )
        session.add(
            JobSource(
                name="Jobicy",
                access_method="api",
                base_url="https://jobicy.com/api/jobs",
                documentation_url="https://jobicy.com/jobs-rss-feed",
                terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
                robots_url="https://jobicy.com/robots.txt",
                robots_target_url="https://jobicy.com/api/jobs",
                robots_check_status="allowed",
                robots_checked_at=checked_at,
                robots_checked_path="https://jobicy.com/api/jobs",
                terms_reviewed_at=checked_at,
                last_compliance_check_at=checked_at,
                compliance_status="approved",
                enabled=True,
            )
        )
        session.add(
            AutomationSettings(
                id=1,
                enabled=True,
                last_run_status="blocked",
                last_run_summary="Perfil profissional ainda não aprovado.",
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/dashboard")
        with test_session() as session:
            automation = session.get(AutomationSettings, 1)
            assert automation is not None
            assert automation.last_run_status == "never"
            assert automation.last_run_summary == ""
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert "Perfil profissional ainda não aprovado" not in response.text
    assert "Aguardando próximo ciclo" in response.text
    assert "Bloqueado por pré-requisito" not in response.text



def test_dashboard_includes_vacancies_from_partial_search_run() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    started_at = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    finished_at = datetime(2026, 12, 18, 12, 5, tzinfo=UTC)

    with test_session() as session:
        profile = Profile(
            github_url="https://github.com/example",
            career_goal="Python e infraestrutura",
            desired_level="junior",
            work_mode="remoto",
            locations="Brasília - DF",
            priorities="Python Linux",
            resume_original_name="cv.pdf",
            resume_stored_name="cv.pdf",
            review_status="approved",
        )
        source = JobSource(
            name="Jobicy",
            access_method="api",
            base_url="https://jobicy.com/api/jobs",
            documentation_url="https://jobicy.com/jobs-rss-feed",
            terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
            robots_url="https://jobicy.com/robots.txt",
            robots_target_url="https://jobicy.com/api/jobs",
            compliance_status="pending_robots_review",
            enabled=False,
        )
        session.add_all([profile, source])
        session.flush()
        posting = JobPosting(
            source_id=source.id,
            external_id="partial-opening",
            duplicate_fingerprint="c" * 64,
            title="Vaga preservada em coleta parcial",
            company_name="Example",
            description="Anúncio recebido antes do limite de paginação.",
            job_url="https://jobicy.com/jobs/partial-opening",
            first_seen_at=started_at,
            last_seen_at=finished_at,
            availability_status="unknown",
        )
        session.add(posting)
        session.flush()
        session.add(
            JobMatchResult(
                profile_id=profile.id,
                job_posting_id=posting.id,
                score=Decimal("88"),
                criterion_scores={},
                requirements_met=["Python"],
                requirements_missing=["Kubernetes"],
                activity_keywords_matched=[],
                activity_keywords_missing=[],
                explanation="Compatibilidade preservada durante uma coleta parcial.",
            )
        )
        run = SearchRun(
            source_id=source.id,
            triggered_by="manual",
            status="partial",
            query_parameters={"tag": "python", "source_name": "Jobicy"},
            records_received=1,
            postings_created=1,
            started_at=started_at,
            finished_at=finished_at,
        )
        session.add(run)
        session.commit()
        run_id = run.id

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get(f"/dashboard?search_run_id={run_id}")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert "Vaga preservada em coleta parcial" in response.text
    assert "Compatibilidade preservada durante uma coleta parcial." in response.text



def test_posting_freshness_separates_discovery_from_publication_age() -> None:
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    posting = SimpleNamespace(
        first_seen_at=now - timedelta(days=1),
        published_at=now - timedelta(days=40),
        last_seen_at=now - timedelta(days=1),
    )

    freshness = _posting_freshness_metadata(posting, now=now)

    assert freshness == {
        "discovery_label": "Recém-descoberta",
        "age_label": "Anúncio antigo",
        "unseen_days": 1,
    }
