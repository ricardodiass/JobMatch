"""Consistent keyword-query parsing and matching across vacancy sources.

Comma/semicolon (or OR/ou) separates alternatives. Words inside one alternative
are required together, which avoids returning a job that matches only one word
from a multi-word query.
"""

import re
import unicodedata

_SEARCH_ALIASES = {
    "amazon web services": "aws",
    "google cloud": "gcp",
    "node js": "node.js",
    "nodejs": "node.js",
    "next js": "next.js",
    "nextjs": "next.js",
    "fast api": "fastapi",
    "postgres": "postgresql",
    "k8s": "kubernetes",
    "kube": "kubernetes",
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    ".net": "dotnet",
}
_QUERY_STOPWORDS = {
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "da", "das",
    "do", "dos", "em", "no", "na", "nos", "nas", "por", "para", "com",
    "sem", "e", "ou", "que", "ao", "aos", "the", "and", "or", "of", "to",
    "in", "on", "with", "for", "from", "by", "an", "is", "are", "be", "at",
}
_TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:\\.[a-z0-9]+)?(?:[+#]+)?")


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )


def _canonicalize(value: str) -> str:
    normalized = _fold(value)
    for alias, canonical in sorted(
        _SEARCH_ALIASES.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        pattern = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        normalized = re.sub(pattern, canonical, normalized)
    return normalized


def _tokens(value: str) -> set[str]:
    return {
        token
        for token in _TOKEN_PATTERN.findall(_canonicalize(value))
        if token not in _QUERY_STOPWORDS and len(token) > 1
    }


def parse_search_query(query: str) -> list[set[str]]:
    """Parse alternatives (OR) containing required words (AND)."""
    if not isinstance(query, str):
        return []
    alternatives = re.split(r"[,;]|\\s+(?:or|ou)\\s+", query.strip(), flags=re.IGNORECASE)
    groups = []
    for alternative in alternatives:
        tokens = _tokens(alternative)
        if tokens:
            groups.append(tokens)
    return groups


def is_native_single_tag_query(query: str) -> bool:
    """Whether each OR alternative is one API-safe tag rather than a phrase."""
    groups = parse_search_query(query)
    return bool(groups) and all(len(group) == 1 for group in groups)


def search_query_matches(query: str, *fields: object) -> bool:
    """Match any alternative, requiring all meaningful tokens in that alternative."""
    groups = parse_search_query(query)
    if not groups:
        return False

    text_parts: list[str] = []
    for field in fields:
        if field is None:
            continue
        if isinstance(field, (list, tuple, set)):
            text_parts.extend(str(item) for item in field if item is not None)
        else:
            text_parts.append(str(field))
    available = _tokens(" ".join(text_parts))
    return any(group.issubset(available) for group in groups)
