"""Explainable rule-based job/profile compatibility scoring."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import yaml

DEFAULT_WEIGHTS = {
    "technologies": 30,
    "activities": 20,
    "experience_level": 15,
    "location_and_work_mode": 15,
    "education": 10,
    "role_alignment": 10,
}
DEFAULT_EVIDENCE_SCORES = {
    "github_verified": 1.0,
    "project_reference": 0.85,
    "resume_declared": 0.65,
}
SKILL_ALIASES = {
    "k8s": "kubernetes",
    "kube": "kubernetes",
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "nodejs": "node.js",
    "node js": "node.js",
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "c sharp": "c#",
    "dotnet": ".net",
    "amazon web services": "aws",
    "gcp": "google cloud",
}
STOPWORDS = {
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "da", "das", "do",
    "dos", "em", "no", "na", "nos", "nas", "por", "para", "com", "sem", "e",
    "ou", "que", "ao", "aos", "the", "and", "or", "of", "to", "in", "on", "with",
    "for", "from", "by", "an", "is", "are", "be", "at",
}
ROLE_GENERIC_TOKENS = {
    "engineer", "engenheiro", "engenheira", "developer", "desenvolvedor",
    "desenvolvedora", "programmer", "programador", "programadora",
    "analyst", "analista", "specialist", "especialista", "junior", "jr",
    "pleno", "mid", "senior", "sr", "intern", "internship", "estagio",
    "estagiario", "estagiaria", "trainee", "lead", "tech", "technology",
    "tecnologia", "profissional", "professional",
}
LEVEL_ALIASES = {
    "estagio": 0,
    "intern": 0,
    "internship": 0,
    "trainee": 1,
    "junior": 2,
    "entry level": 2,
    "entry-level": 2,
    "pleno": 3,
    "mid": 3,
    "mid level": 3,
    "mid-level": 3,
    "senior": 4,
    "especialista": 5,
    "specialist": 5,
    "lead": 5,
    "tech lead": 5,
}
CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "matching.yaml"


def _plain_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    no_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", no_marks).strip()


def normalize_skill(value: str) -> str:
    """Normalize common technology aliases before matching."""
    normalized = _plain_text(value).strip(" .")
    return SKILL_ALIASES.get(normalized, normalized)


def load_matching_config(path: Path | None = None) -> dict[str, Any]:
    """Load and validate configurable criterion weights and evidence strengths."""
    config_path = path or CONFIG_PATH
    if not config_path.is_file():
        raise FileNotFoundError(
            "Arquivo de configuração de compatibilidade não encontrado: "
            f"{config_path}"
        )

    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    weights = config.get("weights", DEFAULT_WEIGHTS)
    evidence = config.get("technology_evidence", DEFAULT_EVIDENCE_SCORES)
    role_synonyms = config.get("role_synonyms", {})

    if set(weights) != set(DEFAULT_WEIGHTS):
        raise ValueError(
            "Os pesos devem conter exatamente os seis critérios de compatibilidade."
        )
    if any(not isinstance(value, (int, float)) or value < 0 for value in weights.values()):
        raise ValueError("Os pesos devem ser números não negativos.")
    if sum(weights.values()) != 100:
        raise ValueError("A soma dos pesos de compatibilidade deve ser 100.")
    for key in DEFAULT_EVIDENCE_SCORES:
        if key not in evidence or not 0 <= float(evidence[key]) <= 1:
            raise ValueError(f"Pontuação de evidência inválida: {key}.")

    return {
        "weights": weights,
        "technology_evidence": evidence,
        "activity_synonyms": config.get("activity_synonyms", {}),
        "role_synonyms": role_synonyms,
    }


def _items(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(";") if part.strip()]
    if isinstance(value, list):
        return [str(part).strip() for part in value if part is not None and str(part).strip()]
    return []


def _profile_skills(
    profile: dict,
    evidence_scores: dict[str, float],
) -> dict[str, tuple[float, str]]:
    result: dict[str, tuple[float, str]] = {}
    for item in profile.get("skills", []):
        if isinstance(item, str):
            name = item
            classification = "declarada"
        elif isinstance(item, dict):
            name = str(item.get("name") or "")
            classification = str(item.get("classification") or "declarada")
        else:
            continue
        if not name:
            continue

        if classification == "comprovada" or classification.startswith("comprovada"):
            strength = float(evidence_scores["github_verified"])
            label = "linguagem principal identificada em repositório"
        elif classification == "referenciada_em_projeto":
            strength = float(evidence_scores["project_reference"])
            label = "referenciada em projeto"
        else:
            strength = float(evidence_scores["resume_declared"])
            label = "declarada no currículo"

        canonical = normalize_skill(name)
        previous = result.get(canonical)
        if previous is None or strength > previous[0]:
            result[canonical] = (strength, label)
    return result


def _skill_score(
    profile: dict,
    job: dict,
    evidence_scores: dict[str, float],
) -> tuple[float, list[str], list[str]]:
    required = list(
        dict.fromkeys(normalize_skill(item) for item in _items(job.get("technologies")))
    )
    if not required:
        return 100.0, [], []

    known = _profile_skills(profile, evidence_scores)
    points = []
    met = []
    missing = []
    for skill in required:
        evidence = known.get(skill)
        display = skill
        if evidence:
            points.append(evidence[0])
            met.append(f"{display} — {evidence[1]}")
        else:
            points.append(0.0)
            missing.append(display)
    return sum(points) / len(points) * 100, met, missing


def _canonicalize_phrases(text: str, synonyms: dict[str, str]) -> str:
    """Apply longest phrase aliases first, with boundaries to avoid substrings."""
    normalized = _plain_text(text)
    for alias, canonical in sorted(
        synonyms.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        pattern = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        normalized = re.sub(pattern, canonical, normalized)
    return normalized


def _activity_tokens(values: list[str], synonyms: dict[str, str]) -> set[str]:
    text = _canonicalize_phrases(" ".join(values), synonyms)
    tokens = re.findall(r"[a-z0-9+#]+(?:\.[a-z0-9+#]+)*", text)
    return {
        token
        for token in tokens
        if token not in STOPWORDS and len(token) > 2
    }


def _role_alignment_score(
    profile: dict,
    job: dict,
    synonyms: dict[str, str],
) -> tuple[float, list[str], list[str], bool]:
    """Compare professional intent with the job role, not demonstrated experience."""
    preferences = profile.get("preferences") or {}
    career_goal = str(
        preferences.get("career_goal") or profile.get("career_goal") or ""
    ).strip()
    job_title = str(job.get("title") or "").strip()
    if not career_goal or not job_title:
        return 0.0, [], [], False

    required = _activity_tokens([career_goal], synonyms) - ROLE_GENERIC_TOKENS
    if not required:
        return 0.0, [], [], False

    role_text = [
        job_title,
        str(job.get("description") or ""),
        *_items(job.get("activities")),
    ]
    available = _activity_tokens(role_text, synonyms) - ROLE_GENERIC_TOKENS
    matched = sorted(required & available)
    missing = sorted(required - available)
    return len(matched) / len(required) * 100, matched, missing, True


def _profile_activity_text(profile: dict) -> list[str]:
    activities = []
    activities.extend(_items(profile.get("experience")))
    activities.extend(_items(profile.get("activities")))
    # Career goals and priorities describe interests, not demonstrated experience.
    github = profile.get("github") or {}
    for repository in github.get("repositories", []):
        if isinstance(repository, dict):
            activities.extend(_items(repository.get("description")))
            activities.extend(_items(repository.get("topics")))
    return activities


def _activity_score(
    profile: dict,
    job: dict,
    synonyms: dict[str, str],
) -> tuple[float, list[str], list[str]]:
    required = _activity_tokens(_items(job.get("activities")), synonyms)
    if not required:
        return 100.0, [], []
    available = _activity_tokens(_profile_activity_text(profile), synonyms)
    matched = sorted(required & available)
    missing = sorted(required - available)
    return len(matched) / len(required) * 100, matched, missing


def _level_rank(value: str | None) -> int | None:
    normalized = _plain_text(value or "")
    if not normalized or normalized == "indiferente":
        return None
    for alias, rank in LEVEL_ALIASES.items():
        if normalized == _plain_text(alias):
            return rank
    for alias, rank in LEVEL_ALIASES.items():
        if _plain_text(alias) in normalized:
            return rank
    return None


def _level_score(profile: dict, job: dict) -> float:
    preferences = profile.get("preferences") or {}
    profile_level = str(
        profile.get("experience_level") or preferences.get("desired_level") or ""
    )
    job_level = str(job.get("level") or "")
    if _plain_text(profile_level) == "indiferente":
        return 100.0
    if not job_level.strip():
        return 100.0
    profile_rank = _level_rank(profile_level)
    job_rank = _level_rank(job_level)
    if profile_rank is None or job_rank is None:
        return 50.0
    distance = abs(profile_rank - job_rank)
    return {0: 100.0, 1: 75.0, 2: 50.0, 3: 25.0}.get(distance, 10.0)


def _mode_score(profile_mode: str, job_mode: str) -> float:
    profile_value = _plain_text(profile_mode)
    job_value = _plain_text(job_mode)
    if not profile_value or profile_value == "indiferente":
        return 100.0
    if not job_value:
        return 50.0

    aliases = {
        "remoto": "remote",
        "remote": "remote",
        "home office": "remote",
        "hibrido": "hybrid",
        "hybrid": "hybrid",
        "presencial": "onsite",
        "on site": "onsite",
        "onsite": "onsite",
        "on-site": "onsite",
    }
    profile_mode = aliases.get(profile_value, profile_value)
    job_mode = aliases.get(job_value, job_value)
    if profile_mode == job_mode:
        return 100.0
    if {profile_mode, job_mode} == {"remote", "hybrid"}:
        return 70.0
    if {profile_mode, job_mode} == {"hybrid", "onsite"}:
        return 55.0
    return 0.0


def _location_score(profile: dict, job: dict) -> float:
    preferences = profile.get("preferences") or {}
    profile_locations = _items(preferences.get("locations"))
    job_locations = _items(job.get("locations"))
    if not job_locations:
        return 100.0
    if not profile_locations:
        return 50.0

    normalized_profile = [_plain_text(value) for value in profile_locations]
    normalized_jobs = [_plain_text(value) for value in job_locations]
    if any(
        candidate in vacancy or vacancy in candidate
        for candidate in normalized_profile
        for vacancy in normalized_jobs
    ):
        return 100.0
    if any("brasil" in vacancy or "brazil" in vacancy for vacancy in normalized_jobs):
        international_markers = {
            "portugal", "usa", "united states", "canada", "germany",
            "deutschland", "spain", "espanha", "uk", "united kingdom",
            "france", "italy", "italia", "europe", "europa",
        }
        profile_text = " ".join(normalized_profile)
        if not any(marker in profile_text for marker in international_markers):
            # A Brazil-wide listing is eligible for city-specific Brazilian profiles.
            return 100.0
    return 0.0


def _location_mode_score(profile: dict, job: dict) -> float:
    preferences = profile.get("preferences") or {}
    mode = _mode_score(
        str(preferences.get("work_mode") or ""),
        str(job.get("work_mode") or ""),
    )
    location = _location_score(profile, job)
    if not _items(job.get("locations")):
        return mode
    return (mode + location) / 2


def _education_score(profile: dict, job: dict) -> float:
    requirements = _items(job.get("education_requirements"))
    if not requirements:
        return 100.0
    education = _items(profile.get("education"))
    if not education:
        return 0.0

    profile_tokens = _activity_tokens(education, {})
    requirement_scores = []
    for requirement in requirements:
        required_tokens = _activity_tokens([requirement], {})
        if not required_tokens:
            continue
        requirement_scores.append(
            len(required_tokens & profile_tokens) / len(required_tokens)
        )
    if not requirement_scores:
        return 100.0
    return sum(requirement_scores) / len(requirement_scores) * 100


def score_job(
    profile: dict,
    job: dict,
    *,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score compatibility using only vacancy criteria with available information.

    The score is normalized across applicable criteria. Data coverage reports
    how much of the configured criterion weight could actually be evaluated.
    Missing vacancy fields never earn an automatic 100 points.
    """
    settings = config or load_matching_config()
    weights = settings["weights"]
    evidence_scores = settings["technology_evidence"]
    activity_synonyms = {
        _plain_text(key): _plain_text(value)
        for key, value in settings.get("activity_synonyms", {}).items()
    }
    role_synonyms = {
        _plain_text(key): _plain_text(value)
        for key, value in settings.get("role_synonyms", {}).items()
    }

    required_technologies = _items(job.get("technologies"))
    required_activities = _items(job.get("activities"))
    has_level = bool(str(job.get("level") or "").strip())
    has_location_or_mode = bool(
        _items(job.get("locations")) or str(job.get("work_mode") or "").strip()
    )
    has_education = bool(_items(job.get("education_requirements")))
    role_score, role_matched, role_missing, has_role_alignment = (
        _role_alignment_score(profile, job, role_synonyms)
    )

    technology_score, requirements_met, requirements_missing = _skill_score(
        profile,
        job,
        evidence_scores,
    )
    activity_score, activity_matched, activity_missing = _activity_score(
        profile,
        job,
        activity_synonyms,
    )
    level_score = _level_score(profile, job)
    location_mode_score = _location_mode_score(profile, job)
    education_score = _education_score(profile, job)

    evaluated_scores = {
        "technologies": (technology_score, bool(required_technologies)),
        "activities": (activity_score, bool(required_activities)),
        "experience_level": (level_score, has_level),
        "location_and_work_mode": (location_mode_score, has_location_or_mode),
        "education": (education_score, has_education),
        "role_alignment": (role_score, has_role_alignment),
    }
    criterion_scores: dict[str, dict[str, Any]] = {}
    applicable_weight = 0.0
    weighted_total = 0.0

    for key, (criterion_score, available) in evaluated_scores.items():
        weight = float(weights[key])
        criterion_scores[key] = {
            "score": round(criterion_score, 2) if available else None,
            "weight": weight,
            "available": available,
        }
        if key == "role_alignment":
            criterion_scores[key]["matched"] = role_matched
            criterion_scores[key]["missing"] = role_missing
        if available:
            applicable_weight += weight
            weighted_total += criterion_score * weight

    data_coverage = round(applicable_weight, 2)
    final_score = (
        round(weighted_total / applicable_weight, 2)
        if applicable_weight
        else 0.0
    )
    profile_fingerprint = hashlib.sha256(
        json.dumps(profile, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    config_fingerprint = hashlib.sha256(
        json.dumps(settings, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    criterion_scores["metadata"] = {
        "data_coverage": data_coverage,
        "available_weight": round(applicable_weight, 2),
        "total_weight": 100.0,
        "version": 3,
        "profile_fingerprint": profile_fingerprint,
        "config_fingerprint": config_fingerprint,
    }

    met_count = len(requirements_met)
    missing_count = len(requirements_missing)
    if applicable_weight:
        explanation = (
            f"Compatibilidade de {final_score:.1f}% com cobertura de informações "
            f"de {data_coverage:.0f}%. "
            f"{met_count} requisito(s) técnico(s) atendido(s) e "
            f"{missing_count} pendente(s)."
        )
    else:
        explanation = (
            "Dados insuficientes para calcular a compatibilidade: a vaga não informa "
            "requisitos estruturados nos critérios avaliados."
        )

    return {
        "score": final_score,
        "data_coverage": data_coverage,
        "criterion_scores": criterion_scores,
        "requirements_met": requirements_met,
        "requirements_missing": requirements_missing,
        "activity_keywords_matched": activity_matched,
        "activity_keywords_missing": activity_missing,
        "role_alignment_matched": role_matched,
        "role_alignment_missing": role_missing,
        "explanation": explanation,
        "matching_version": 3,
        "score_is_compatibility_not_hiring_probability": True,
    }
