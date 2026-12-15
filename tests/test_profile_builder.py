import yaml

from jobmatch.services.github_importer import GitHubProfile, GitHubRepository
from jobmatch.services.profile_builder import build_profile_draft, serialize_profile_yaml


def test_profile_builder_keeps_skill_provenance_and_sections_separate() -> None:
    github = GitHubProfile(
        username="sample",
        profile_url="https://github.com/sample",
        display_name="Sample Developer",
        bio=None,
        location=None,
        public_repositories_count=1,
        repository_limit_reached=False,
        repositories=[
            GitHubRepository(
                name="sample-api",
                full_name="sample/sample-api",
                url="https://github.com/sample/sample-api",
                description="API project",
                language="Python",
                topics=["backend"],
                updated_at="2026-12-01T10:00:00Z",
                readme="Built with FastAPI, Docker and Kubernetes (k8s).",
            )
        ],
    )
    resume_text = """ana@example.com
Formação Acadêmica
Tecnologia em Análise e Desenvolvimento de Sistemas
Experiência Profissional
Desenvolvimento de aplicações com JavaScript e Python.
Certificações
Curso de Linux
Idiomas
Inglês intermediário
Competências
JavaScript, Python
"""
    draft = build_profile_draft(
        resume_text=resume_text,
        resume_filename="resume.docx",
        github=github,
        preferences={"career_goal": "Backend", "desired_level": "junior"},
    )

    skills = {item["name"]: item for item in draft["skills"]}

    assert draft["personal"]["email"] == "ana@example.com"
    assert draft["personal"]["name"] is None
    assert draft["education"] == ["Tecnologia em Análise e Desenvolvimento de Sistemas"]
    assert draft["experience"] == ["Desenvolvimento de aplicações com JavaScript e Python."]
    assert draft["certifications"] == ["Curso de Linux"]
    assert draft["languages"] == ["Inglês intermediário"]
    assert skills["Python"]["classification"] == "comprovada"
    assert skills["FastAPI"]["classification"] == "referenciada_em_projeto"
    assert skills["JavaScript"]["classification"] == "declarada"
    assert "Java" not in skills
    assert draft["profile_status"] == "awaiting_review"


def test_profile_yaml_serialization_preserves_unicode() -> None:
    serialized = serialize_profile_yaml({"education": ["Análise e Desenvolvimento de Sistemas"]})
    loaded = yaml.safe_load(serialized)

    assert loaded["education"] == ["Análise e Desenvolvimento de Sistemas"]
