from pathlib import Path

import pytest
import yaml

from jobmatch.services.matching_engine import (
    load_matching_config,
    normalize_skill,
    score_job,
)


def test_technology_evidence_gives_extra_weight_to_github_proof() -> None:
    profile = {
        "skills": [
            {"name": "Python", "classification": "comprovada"},
            {"name": "FastAPI", "classification": "referenciada_em_projeto"},
            {"name": "Docker", "classification": "declarada"},
        ],
        "preferences": {"desired_level": "junior", "work_mode": "remoto"},
    }
    job = {
        "technologies": ["Python", "FastAPI", "Docker", "K8s"],
        "level": "junior",
        "work_mode": "remoto",
    }

    result = score_job(profile, job)

    assert result["criterion_scores"]["technologies"]["score"] == 55.0
    assert len(result["requirements_met"]) == 3
    assert result["requirements_missing"] == ["kubernetes"]
    assert result["score_is_compatibility_not_hiring_probability"] is True


def test_skill_synonyms_are_normalized() -> None:
    assert normalize_skill("K8S") == "kubernetes"
    assert normalize_skill("Postgres") == "postgresql"
    assert normalize_skill("NodeJS") == "node.js"
    assert normalize_skill("JS") == "javascript"


def test_activity_synonyms_can_match_different_wording() -> None:
    profile = {
        "experience": ["Atuação com monitoramento e observabilidade de infraestrutura."],
        "preferences": {"career_goal": "Automação de operações"},
    }
    job = {
        "activities": ["monitoramento", "infraestrutura", "automação"],
    }

    result = score_job(profile, job)

    assert result["criterion_scores"]["activities"]["score"] == pytest.approx(66.67)
    assert result["activity_keywords_missing"] == ["automation"]


def test_level_location_and_work_mode_are_scored() -> None:
    profile = {
        "skills": [],
        "education": ["Tecnologia em Análise de Sistemas"],
        "preferences": {
            "desired_level": "junior",
            "work_mode": "remoto",
            "locations": "Remoto no Brasil",
        },
    }
    job = {
        "level": "pleno",
        "work_mode": "remoto",
        "locations": ["Brasil"],
        "education_requirements": ["Análise de Sistemas"],
    }

    result = score_job(profile, job)

    assert result["criterion_scores"]["experience_level"]["score"] == 75.0
    assert result["criterion_scores"]["location_and_work_mode"]["score"] == 100.0
    assert result["criterion_scores"]["education"]["score"] == 100.0
    assert result["data_coverage"] == 40.0


def test_unspecified_job_criteria_do_not_reduce_compatibility() -> None:
    profile = {"skills": [], "preferences": {"desired_level": "indiferente"}}
    result = score_job(profile, {})

    assert result["score"] == 0.0
    assert result["data_coverage"] == 0.0
    assert "Dados insuficientes" in result["explanation"]
    assert result["criterion_scores"]["technologies"]["available"] is False
    assert result["requirements_met"] == []
    assert result["requirements_missing"] == []


def test_matching_weights_must_sum_to_one_hundred(tmp_path: Path) -> None:
    config_path = tmp_path / "matching.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "weights": {
                    "technologies": 30,
                    "activities": 20,
                    "experience_level": 15,
                    "location_and_work_mode": 15,
                    "education": 9,
                    "role_alignment": 10,
                },
                "technology_evidence": {
                    "github_verified": 1.0,
                    "project_reference": 0.85,
                    "resume_declared": 0.65,
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="soma dos pesos"):
        load_matching_config(config_path)


def test_default_matching_config_has_requested_weights() -> None:
    config = load_matching_config()

    assert config["technology_evidence"] == {
        "github_verified": 0.90,
        "project_reference": 0.75,
        "resume_declared": 0.55,
    }
    assert config["weights"] == {
        "technologies": 30,
        "activities": 20,
        "experience_level": 15,
        "location_and_work_mode": 15,
        "education": 10,
        "role_alignment": 10,
    }


def test_career_goal_and_priorities_are_not_treated_as_experience() -> None:
    profile = {
        "skills": [],
        "experience": [],
        "activities": [],
        "preferences": {
            "career_goal": "Automação de infraestrutura",
            "priorities": "Monitoramento e observabilidade",
        },
    }
    result = score_job(
        profile,
        {"activities": ["automação", "monitoramento", "observabilidade"]},
    )

    assert result["criterion_scores"]["activities"]["score"] == 0.0
    assert result["activity_keywords_matched"] == []
    assert result["activity_keywords_missing"]


def test_data_coverage_excludes_unspecified_criteria_from_score() -> None:
    profile = {
        "skills": [{"name": "Python", "classification": "declarada"}],
        "experience": [],
        "activities": [],
        "preferences": {},
    }
    result = score_job(profile, {"technologies": ["Python", "Docker"]})

    assert result["data_coverage"] == 30.0
    assert result["score"] == 27.5
    assert result["criterion_scores"]["activities"]["score"] is None
    assert result["criterion_scores"]["activities"]["available"] is False


def test_role_alignment_uses_career_goal_without_claiming_proven_experience() -> None:
    profile = {
        "skills": [],
        "experience": [],
        "activities": [],
        "preferences": {
            "career_goal": "DevOps e infraestrutura",
            "desired_level": "estagio",
        },
    }
    result = score_job(
        profile,
        {
            "title": "DevOps Engineer",
            "description": "Atuação com infraestrutura Linux e ambientes cloud.",
        },
    )

    role = result["criterion_scores"]["role_alignment"]
    assert role["available"] is True
    assert role["score"] == 100.0
    assert role["matched"] == ["devops", "infrastructure"]
    assert role["missing"] == []
    assert result["criterion_scores"]["activities"]["available"] is False
    assert result["matching_version"] == 3


def test_role_alignment_reports_partial_and_missing_goal_terms() -> None:
    profile = {
        "preferences": {"career_goal": "Backend e infraestrutura"},
        "skills": [],
        "experience": [],
    }
    result = score_job(
        profile,
        {
            "title": "Backend Developer",
            "description": "Construção de APIs e serviços.",
        },
    )

    role = result["criterion_scores"]["role_alignment"]
    assert role["score"] == 50.0
    assert role["matched"] == ["backend"]
    assert role["missing"] == ["infrastructure"]


def test_activity_synonyms_match_multiword_and_english_responsibilities() -> None:
    profile = {
        "experience": [
            "Monitoramento de infraestrutura, redes e resposta a incidentes."
        ],
        "skills": [],
    }
    result = score_job(
        profile,
        {
            "activities": [
                "Monitoring infrastructure",
                "Network administration",
                "Incident response",
            ]
        },
    )

    assert result["criterion_scores"]["activities"]["score"] == 100.0
    assert result["activity_keywords_missing"] == []


def test_brazil_wide_remote_listing_matches_brazilian_city_preference() -> None:
    profile = {
        "skills": [],
        "preferences": {
            "desired_level": "junior",
            "work_mode": "remoto",
            "locations": "Brasília - DF",
        },
    }
    result = score_job(
        profile,
        {
            "work_mode": "remote",
            "locations": ["Brazil"],
        },
    )

    assert result["criterion_scores"]["location_and_work_mode"]["score"] == 100.0


def test_role_synonyms_match_equivalent_portuguese_and_english_titles() -> None:
    profile = {
        "skills": [],
        "preferences": {"career_goal": "Engenheiro de software"},
    }
    result = score_job(
        profile,
        {"title": "Software Engineer", "description": "Build and maintain software."},
    )

    role = result["criterion_scores"]["role_alignment"]
    assert role["available"] is True
    assert role["score"] == 100.0
    assert role["matched"] == ["softwaredevelopment"]
    assert role["missing"] == []
