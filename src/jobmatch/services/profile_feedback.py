"""Summarize resume and GitHub analysis for the final profile report."""

from collections import Counter
from typing import Any


def _text_items(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if item is not None and str(item).strip()]


def build_profile_feedback(profile: dict[str, Any]) -> dict[str, Any]:
    """Create transparent, evidence-based feedback without inventing qualifications."""
    sources = profile.get("sources") or {}
    resume_source = sources.get("resume") or {}
    github_source = sources.get("github") or {}
    github = profile.get("github") or {}
    skills = profile.get("skills") or []

    experience = _text_items(profile.get("experience"))
    education = _text_items(profile.get("education"))
    certifications = _text_items(profile.get("certifications"))
    languages = _text_items(profile.get("languages"))
    resume_skill_names: set[str] = set()
    github_skill_names: set[str] = set()
    for item in skills:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        evidence = item.get("evidence") or []
        curriculum_evidence = any(
            isinstance(record, dict) and record.get("source") == "curriculum"
            for record in evidence
        )
        github_evidence = any(
            isinstance(record, dict) and record.get("source") != "curriculum"
            for record in evidence
        )
        if curriculum_evidence or (not evidence and item.get("classification") == "declarada"):
            resume_skill_names.add(name)
        if github_evidence or (
            not evidence
            and str(item.get("classification") or "").startswith(
                ("comprovada", "referenciada_em_projeto")
            )
        ):
            github_skill_names.add(name)
    text_characters = int(resume_source.get("text_characters") or 0)

    resume_feedback: list[str] = []
    if experience:
        resume_feedback.append(
            f"{'Foi identificado' if len(experience) == 1 else 'Foram identificados'} "
            f"{len(experience)} {'registro' if len(experience) == 1 else 'registros'} "
            "na seção de experiência."
        )
    else:
        resume_feedback.append(
            "Não foi identificada uma seção clara de experiência profissional. "
            "Confira se ela existe no currículo e se o título está bem definido."
        )
    if education:
        resume_feedback.append(
            f"{'Foi identificado' if len(education) == 1 else 'Foram identificados'} "
            f"{len(education)} {'registro' if len(education) == 1 else 'registros'} "
            "de formação."
        )
    else:
        resume_feedback.append(
            "Não foi identificada uma seção clara de formação acadêmica."
        )
    if resume_skill_names:
        resume_feedback.append(
            f"{'Foi reconhecida' if len(resume_skill_names) == 1 else 'Foram reconhecidas'} "
            f"{len(resume_skill_names)} "
            f"{'competência mencionada' if len(resume_skill_names) == 1
                else 'competências mencionadas'} "
            "no currículo."
        )
    else:
        resume_feedback.append(
            "Poucas competências técnicas foram reconhecidas automaticamente. "
            "Confira se as tecnologias estão descritas por extenso no currículo."
        )
    if certifications:
        resume_feedback.append(
            f"{'Foi encontrado' if len(certifications) == 1 else 'Foram encontrados'} "
            f"{len(certifications)} "
            f"{'registro de certificação ou curso' if len(certifications) == 1
                else 'registros de certificações ou cursos'}."
        )
    else:
        resume_feedback.append(
            "Nenhuma certificação ou curso foi separado automaticamente. "
            "Inclua uma seção própria caso tenha esses registros."
        )
    if not languages:
        resume_feedback.append(
            "Não foi identificada uma seção de idiomas. Inclua níveis como básico, "
            "intermediário ou avançado."
        )
    if text_characters < 200:
        resume_feedback.append(
            "Pouco texto foi extraído do arquivo. Se o PDF for digitalizado como imagem, "
            "envie uma versão com texto selecionável ou DOCX."
        )

    core_resume_data = bool(experience or education or resume_skill_names)
    resume_status = (
        "good"
        if text_characters >= 200 and core_resume_data
        else "partial"
        if text_characters > 0
        else "attention"
    )

    repositories = github.get("repositories") or []
    repository_languages = Counter(
        str(item.get("language")).strip()
        for item in repositories
        if isinstance(item, dict) and item.get("language")
    )
    topic_counts = Counter(
        str(topic).strip()
        for item in repositories
        if isinstance(item, dict)
        for topic in _text_items(item.get("topics"))
    )
    github_evidence_skills = sorted(github_skill_names)
    public_repositories = int(github_source.get("public_repositories_count") or 0)
    imported_repositories = int(
        github_source.get("repositories_imported", len(repositories)) or 0
    )
    limit_reached = bool(github_source.get("repository_limit_reached"))
    github_status = (
        "good"
        if imported_repositories > 0 and not limit_reached
        else "partial"
        if imported_repositories > 0 or public_repositories > 0 or limit_reached
        else "attention"
    )

    github_feedback: list[str] = []
    if imported_repositories:
        github_feedback.append(
            f"{imported_repositories} "
            f"{'repositório público foi analisado' if imported_repositories == 1
                else 'repositórios públicos foram analisados'}."
        )
    elif public_repositories:
        github_feedback.append(
            "A conta possui repositórios públicos, mas nenhum foi importado nesta consulta."
        )
    else:
        github_feedback.append(
            "Nenhum repositório público foi encontrado para análise. "
            "Confirme o endereço e a visibilidade dos seus projetos."
        )
    if repository_languages:
        github_feedback.append(
            "Linguagens identificadas: "
            + ", ".join(
                name for name, _count in repository_languages.most_common(8)
            )
            + "."
        )
    else:
        github_feedback.append(
            "Nenhuma linguagem principal foi identificada nos repositórios importados."
        )
    if github_evidence_skills:
        github_feedback.append(
            f"{'Foi identificada' if len(github_evidence_skills) == 1 else 'Foram identificadas'} "
            f"{len(github_evidence_skills)} "
            f"{'competência' if len(github_evidence_skills) == 1 else 'competências'} "
            "com evidência em projetos públicos."
        )
    else:
        github_feedback.append(
            "Não foram encontradas referências técnicas suficientes nos metadados, "
            "linguagens ou READMEs dos repositórios importados."
        )
    if limit_reached:
        github_feedback.append(
            "O limite de repositórios da importação foi atingido; a análise pode não "
            "incluir toda a conta."
        )

    return {
        "resume": {
            "status": resume_status,
            "filename": str(resume_source.get("filename") or ""),
            "text_characters": text_characters,
            "experience_count": len(experience),
            "education_count": len(education),
            "certification_count": len(certifications),
            "language_count": len(languages),
            "skill_count": len(resume_skill_names),
            "skills": sorted(resume_skill_names),
            "has_email": bool((profile.get("personal") or {}).get("email")),
            "has_phone": bool((profile.get("personal") or {}).get("phone")),
            "feedback": resume_feedback,
        },
        "github": {
            "status": github_status,
            "username": str(github_source.get("username") or ""),
            "profile_url": str(github_source.get("profile_url") or ""),
            "public_repositories_count": public_repositories,
            "repositories_imported": imported_repositories,
            "repository_limit_reached": limit_reached,
            "languages": [
                {"name": name, "count": count}
                for name, count in repository_languages.most_common(8)
            ],
            "topics": [
                {"name": name, "count": count}
                for name, count in topic_counts.most_common(12)
            ],
            "evidence_skills": github_evidence_skills,
            "feedback": github_feedback,
        },
    }
