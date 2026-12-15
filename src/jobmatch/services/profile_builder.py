"""Build a reviewable, evidence-based profile draft from local resume and GitHub data."""

import re
from datetime import UTC, datetime

import yaml

from jobmatch.services.github_importer import GitHubProfile

SKILL_PATTERNS: dict[str, tuple[str, ...]] = {
    "Python": (r"python",),
    "FastAPI": (r"fastapi",),
    "Django": (r"django",),
    "Flask": (r"flask",),
    "Java": (r"java",),
    "JavaScript": (r"javascript", r"\bjs\b"),
    "TypeScript": (r"typescript", r"\bts\b"),
    "Node.js": (r"node\.js", r"nodejs"),
    "React": (r"react(?:\.js)?",),
    "Next.js": (r"next\.js", r"nextjs"),
    "HTML": (r"\bhtml5?\b",),
    "CSS": (r"\bcss3?\b",),
    "SQL": (r"\bsql\b",),
    "PostgreSQL": (r"postgres(?:ql)?",),
    "MySQL": (r"mysql",),
    "SQLite": (r"sqlite",),
    "Redis": (r"redis",),
    "Docker": (r"docker",),
    "Kubernetes": (r"kubernetes", r"\bk8s\b"),
    "Linux": (r"\blinux\b", r"ubuntu", r"debian", r"red hat"),
    "Bash": (r"\bbash\b", r"shell script"),
    "PowerShell": (r"powershell",),
    "Git": (r"\bgit\b",),
    "GitHub Actions": (r"github actions",),
    "Ansible": (r"ansible",),
    "Terraform": (r"terraform",),
    "AWS": (r"\baws\b", r"amazon web services"),
    "Azure": (r"\bazure\b",),
    "Google Cloud": (r"google cloud", r"\bgcp\b"),
    "Prometheus": (r"prometheus",),
    "Grafana": (r"grafana",),
    "Jenkins": (r"jenkins",),
    "Nginx": (r"nginx",),
    "Java": (r"\bjava\b",),
    "C": (r"\blinguagem c\b", r"\bc language\b"),
    "C++": (r"c\+\+",),
    "C#": (r"c#", r"c sharp"),
    "Go": (r"\bgolang\b", r"\bgo language\b"),
    "PHP": (r"\bphp\b",),
    "Ruby": (r"\bruby\b",),
    "Rust": (r"\brust\b",),
    "GraphQL": (r"graphql",),
    "REST": (r"\brest(?:ful)?\b",),
    "RabbitMQ": (r"rabbitmq",),
    "Kafka": (r"\bkafka\b",),
    "MongoDB": (r"mongodb",),
}

SECTION_ALIASES = {
    "education": {
        "formacao academica", "formacao", "educacao", "education", "academic background",
    },
    "experience": {
        "experiencia profissional", "experiencia", "historico profissional",
        "professional experience", "work experience",
    },
    "certifications": {
        "certificacoes", "certificados", "cursos", "certifications", "certificates",
    },
    "languages": {"idiomas", "linguas", "languages"},
}
HEADING_PATTERN = re.compile(r"^[\s#*\-–—:|]*([^:|]{2,70})[:|]?[\s]*$")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_PATTERN = re.compile(r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?\d{4,5}[-.\s]?\d{4}")


def _normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9+#. ]", "", value.casefold()).strip()


def _section_lines(text: str) -> dict[str, list[str]]:
    lines = [line.strip(" \t-*•") for line in text.splitlines() if line.strip()]
    aliases = {
        key: {_normalized(alias) for alias in values}
        for key, values in SECTION_ALIASES.items()
    }
    heading_to_key = {
        alias: key for key, values in aliases.items() for alias in values
    }
    output = {key: [] for key in SECTION_ALIASES}
    active: str | None = None

    for line in lines:
        normalized = _normalized(line.rstrip(":"))
        if normalized in heading_to_key:
            active = heading_to_key[normalized]
            continue
        if normalized in heading_to_key.values():
            active = normalized
            continue
        if active:
            output[active].append(line)

    return {key: values for key, values in output.items() if values}


def _find_skills(text: str) -> set[str]:
    found = set()
    for skill, patterns in SKILL_PATTERNS.items():
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns):
            found.add(skill)
    return found


def build_profile_draft(
    *,
    resume_text: str,
    resume_filename: str,
    github: GitHubProfile,
    preferences: dict[str, str | None],
) -> dict:
    """Create a draft profile and retain explicit provenance for each skill."""
    sections = _section_lines(resume_text)
    skills: dict[str, list[dict[str, str]]] = {}

    for skill in sorted(_find_skills(resume_text)):
        skills.setdefault(skill, []).append(
            {"source": "curriculum", "classification": "declarada", "details": resume_filename}
        )

    for repository in github.repositories:
        searchable = " ".join(
            [
                repository.name,
                repository.description or "",
                repository.language or "",
                " ".join(repository.topics),
                repository.readme or "",
            ]
        )
        for skill in _find_skills(searchable):
            if repository.language and skill.casefold() == repository.language.casefold():
                classification = "comprovada_por_linguagem_do_repositorio"
                source = "github_language"
            elif repository.language and skill == "JavaScript" and repository.language == "JavaScript":
                classification = "comprovada_por_linguagem_do_repositorio"
                source = "github_language"
            else:
                classification = "referenciada_em_projeto"
                source = "github_project_metadata_or_readme"
            skills.setdefault(skill, []).append(
                {
                    "source": source,
                    "classification": classification,
                    "repository": repository.full_name,
                    "details": repository.url,
                }
            )

    skill_entries = []
    for skill in sorted(skills):
        evidence = skills[skill]
        if any(item["classification"].startswith("comprovada") for item in evidence):
            classification = "comprovada"
        elif any(item["source"] != "curriculum" for item in evidence):
            classification = "referenciada_em_projeto"
        else:
            classification = "declarada"
        skill_entries.append(
            {"name": skill, "classification": classification, "evidence": evidence}
        )

    email_match = EMAIL_PATTERN.search(resume_text)
    phone_match = PHONE_PATTERN.search(resume_text)
    generated_at = datetime.now(UTC).isoformat()

    return {
        "schema_version": 1,
        "profile_status": "awaiting_review",
        "generated_at": generated_at,
        "sources": {
            "resume": {
                "filename": resume_filename,
                "extraction": "pdfplumber_or_python_docx",
                "processed_locally": True,
            },
            "github": {
                "profile_url": github.profile_url,
                "username": github.username,
                "public_repositories_count": github.public_repositories_count,
                "repositories_imported": len(github.repositories),
                "repository_limit_reached": github.repository_limit_reached,
            },
        },
        "personal": {
            "name": None,
            "email": email_match.group(0) if email_match else None,
            "phone": phone_match.group(0) if phone_match else None,
            "location": None,
        },
        "preferences": preferences,
        "education": sections.get("education", []),
        "experience": sections.get("experience", []),
        "certifications": sections.get("certifications", []),
        "languages": sections.get("languages", []),
        "skills": skill_entries,
        "github": {
            "display_name": github.display_name,
            "bio": github.bio,
            "location": github.location,
            "repositories": [
                {
                    "name": repository.name,
                    "full_name": repository.full_name,
                    "description": repository.description,
                    "language": repository.language,
                    "topics": repository.topics,
                    "url": repository.url,
                    "updated_at": repository.updated_at,
                }
                for repository in github.repositories
            ],
        },
        "review_notes": [
            "Nome e localização pessoal não foram inferidos automaticamente.",
            "Confira todos os dados extraídos antes de aprovar o perfil.",
            "Linguagem principal de repositório é evidência de código; menções em README/descrição são apenas referências.",
            "A lista de competências é limitada ao vocabulário técnico configurado no importador.",
        ],
    }


def serialize_profile_yaml(profile: dict) -> str:
    """Serialize the draft in readable UTF-8 YAML."""
    return yaml.safe_dump(profile, allow_unicode=True, sort_keys=False, width=100)
