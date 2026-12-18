"""Build a reviewable, evidence-based profile draft from local resume and GitHub data."""

import re
import unicodedata
from datetime import UTC, datetime

import yaml

from jobmatch.services.github_importer import GitHubProfile

SKILL_PATTERNS: dict[str, tuple[str, ...]] = {
    "Python": (r"python",),
    "FastAPI": (r"fastapi",),
    "Django": (r"django",),
    "Flask": (r"flask",),
    "Java": (r"\bjava\b",),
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
    "GitLab CI": (r"gitlab ci(?:/cd)?",),
    "Helm": (r"\bhelm\b", r"helm charts?"),
    "Argo CD": (r"argocd", r"argo cd"),
    "Podman": (r"podman",),
    "OpenShift": (r"openshift",),
    "Zabbix": (r"zabbix",),
    "VMware": (r"\bvmware\b", r"vsphere", r"esxi"),
    "VirtualBox": (r"virtualbox",),
    "Proxmox": (r"proxmox",),
    "Hyper-V": (r"hyper[- ]v",),
    "KVM": (r"\bkvm\b",),
    "OpenStack": (r"openstack",),
    "Elasticsearch": (r"elasticsearch",),
    "OpenSearch": (r"opensearch",),
    "Logstash": (r"logstash",),
    "Kibana": (r"kibana",),
    "Loki": (r"\bloki\b",),
    "Alertmanager": (r"alertmanager",),
    "Datadog": (r"datadog",),
    "New Relic": (r"new relic",),
    "OpenSSL": (r"openssl",),
    "LDAP": (r"\bldap\b",),
    "Active Directory": (r"active directory",),
    "HashiCorp Vault": (r"hashicorp vault", r"\bvault\b"),
    "OpenVPN": (r"openvpn",),
    "WireGuard": (r"wireguard",),
    "DNS": (r"\bdns\b",),
    "DHCP": (r"\bdhcp\b",),
    "PKI": (r"\bpki\b",),
    "HSM": (r"\bhsm\b",),
}

SECTION_ALIASES = {
    "education": {
        "formação acadêmica", "formacao academica", "formação", "formacao",
        "educação", "educacao", "education", "academic background",
    },
    "experience": {
        "experiência profissional", "experiencia profissional", "experiência",
        "experiencia", "histórico profissional", "historico profissional",
        "professional experience", "work experience",
    },
    "certifications": {
        "certificações", "certificacoes", "certificados", "cursos",
        "certifications", "certificates",
    },
    "languages": {"idiomas", "línguas", "linguas", "languages"},
}
BOUNDARY_HEADINGS = {
    "competências", "competencias", "habilidades", "skills", "competencies",
    "resumo", "sobre", "about", "profile", "objetivo", "objetivos", "objective",
}
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_PATTERN = re.compile(r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?\d{4,5}[-.\s]?\d{4}")


def _normalized(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9+#. ]", "", without_marks).strip()


def _section_lines(text: str) -> dict[str, list[str]]:
    lines = [line.strip(" \t-*•#") for line in text.splitlines() if line.strip()]
    aliases = {
        key: {_normalized(alias) for alias in values}
        for key, values in SECTION_ALIASES.items()
    }
    heading_to_key = {
        alias: key for key, values in aliases.items() for alias in values
    }
    boundary_headings = {_normalized(value) for value in BOUNDARY_HEADINGS}
    output = {key: [] for key in SECTION_ALIASES}
    active: str | None = None

    for line in lines:
        normalized = _normalized(line.rstrip(":"))
        if normalized in heading_to_key:
            active = heading_to_key[normalized]
            continue
        if normalized in boundary_headings:
            active = None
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
        repository_skills = _find_skills(searchable)
        if repository.language:
            language_name = repository.language.casefold()
            repository_skills.update(
                skill for skill in SKILL_PATTERNS if skill.casefold() == language_name
            )

        for skill in repository_skills:
            is_primary_language = (
                repository.language is not None
                and skill.casefold() == repository.language.casefold()
            )
            classification = (
                "comprovada_por_linguagem_do_repositorio"
                if is_primary_language
                else "referenciada_em_projeto"
            )
            source = (
                "github_language"
                if is_primary_language
                else "github_project_metadata_or_readme"
            )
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

    return {
        "schema_version": 1,
        "profile_status": "awaiting_review",
        "generated_at": datetime.now(UTC).isoformat(),
        "sources": {
            "resume": {
                "filename": resume_filename,
                "extraction": "pdfplumber_or_python_docx",
                "processed_locally": True,
                "text_characters": len(resume_text),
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
            (
                "Linguagem principal de repositório é evidência de código; menções em "
                "README/descrição são apenas referências."
            ),
            "Repositórios derivados de forks não são tratados como projetos próprios.",
            "A lista de competências é limitada ao vocabulário técnico configurado no importador.",
        ],
    }


def serialize_profile_yaml(profile: dict) -> str:
    """Serialize the draft in readable UTF-8 YAML."""
    return yaml.safe_dump(profile, allow_unicode=True, sort_keys=False, width=100)
