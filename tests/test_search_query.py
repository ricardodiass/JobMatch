from jobmatch.services.search_query import (
    is_native_single_tag_query,
    parse_search_query,
    search_query_matches,
)


def test_multi_word_query_requires_every_term_in_the_same_alternative() -> None:
    assert search_query_matches(
        "python devops",
        "DevOps engineer",
        "Automate infrastructure with Python and Linux.",
    )
    assert not search_query_matches(
        "python devops",
        "Python developer",
        "Build APIs with Django.",
    )


def test_comma_and_or_separate_alternatives() -> None:
    assert search_query_matches("python, devops", "Linux DevOps engineer")
    assert search_query_matches("python ou devops", "Backend Python developer")
    assert search_query_matches("python; linux", "Linux systems administrator")
    assert parse_search_query("python, devops") == [{"python"}, {"devops"}]


def test_aliases_and_accents_are_normalized() -> None:
    assert search_query_matches("k8s", "Kubernetes platform engineer")
    assert search_query_matches("node js", "Node.js developer")
    assert search_query_matches("postgres", "PostgreSQL database")
    assert search_query_matches("automacao", "Automação de infraestrutura")


def test_keyword_matching_uses_token_boundaries() -> None:
    assert not search_query_matches("go", "Looking for a great job opportunity")
    assert not search_query_matches("sql", "NoSQL database administrator")


def test_native_tag_detection_only_accepts_single_term_alternatives() -> None:
    assert is_native_single_tag_query("python")
    assert not is_native_single_tag_query("python,devops")
    assert not is_native_single_tag_query("python devops")
    assert not is_native_single_tag_query("backend developer")
