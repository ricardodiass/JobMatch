from jobmatch.services.profile_feedback import build_profile_feedback


def test_profile_feedback_keeps_resume_and_github_skill_evidence_separate() -> None:
    draft = {
        "sources": {
            "resume": {"filename": "cv.pdf", "text_characters": 1200},
            "github": {
                "username": "sample",
                "profile_url": "https://github.com/sample",
                "public_repositories_count": 2,
                "repositories_imported": 2,
                "repository_limit_reached": False,
            },
        },
        "personal": {"email": "sample@example.com", "phone": None},
        "experience": ["Administração de Linux"],
        "education": ["Tecnologia em ADS"],
        "certifications": [],
        "languages": ["Inglês intermediário"],
        "skills": [
            {
                "name": "Python",
                "classification": "comprovada",
                "evidence": [
                    {"source": "curriculum", "classification": "declarada"},
                    {"source": "github_language", "classification": "comprovada"},
                ],
            },
            {
                "name": "Zabbix",
                "classification": "declarada",
                "evidence": [{"source": "curriculum", "classification": "declarada"}],
            },
            {
                "name": "Kubernetes",
                "classification": "referenciada_em_projeto",
                "evidence": [
                    {
                        "source": "github_project_metadata_or_readme",
                        "classification": "referenciada_em_projeto",
                    }
                ],
            },
        ],
        "github": {
            "repositories": [
                {
                    "language": "Python",
                    "topics": ["devops", "monitoring"],
                },
                {
                    "language": "Shell",
                    "topics": ["automation", "monitoring"],
                },
            ]
        },
    }

    feedback = build_profile_feedback(draft)

    assert feedback["resume"]["status"] == "good"
    assert feedback["resume"]["skills"] == ["Python", "Zabbix"]
    assert feedback["resume"]["skill_count"] == 2
    assert feedback["github"]["status"] == "good"
    assert feedback["github"]["evidence_skills"] == ["Kubernetes", "Python"]
    assert any(
        "2 competência(s) com evidência em projetos públicos" in item
        for item in feedback["github"]["feedback"]
    )
    assert all("Kubernetes" not in item and "Python" not in item
               for item in feedback["github"]["feedback"])
    assert [item["name"] for item in feedback["github"]["languages"]] == [
        "Python",
        "Shell",
    ]
    assert feedback["github"]["topics"][0] == {"name": "monitoring", "count": 2}
