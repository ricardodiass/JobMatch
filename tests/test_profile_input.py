from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from jobmatch.services.profile_input import (
    normalize_github_profile_url,
    validate_resume_file,
)


def test_github_profile_url_is_normalized() -> None:
    assert normalize_github_profile_url(" https://github.com/example-user/ ") == (
        "https://github.com/example-user"
    )


@pytest.mark.parametrize(
    "value",
    [
        "http://github.com/example-user",
        "https://github.com/example-user/repository",
        "https://notgithub.com/example-user",
    ],
)
def test_invalid_github_profile_url_is_rejected(value: str) -> None:
    with pytest.raises(ValueError):
        normalize_github_profile_url(value)


def test_valid_pdf_signature_is_accepted() -> None:
    suffix = validate_resume_file("resume.pdf", b"%PDF-1.7 sample", 1024)

    assert suffix == ".pdf"


def test_docx_with_word_document_is_accepted() -> None:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<document />")

    suffix = validate_resume_file("resume.docx", buffer.getvalue(), 1024)

    assert suffix == ".docx"


def test_wrong_file_type_is_rejected() -> None:
    with pytest.raises(ValueError, match="PDF ou DOCX"):
        validate_resume_file("resume.txt", b"plain text", 1024)


def test_invalid_pdf_content_is_rejected() -> None:
    with pytest.raises(ValueError, match="PDF válido"):
        validate_resume_file("resume.pdf", b"not a pdf", 1024)


def test_file_over_size_limit_is_rejected() -> None:
    with pytest.raises(ValueError, match="excede"):
        validate_resume_file("resume.pdf", b"%PDF-" + b"x" * 20, 10)

def test_docx_with_excessive_uncompressed_content_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(
        "jobmatch.services.profile_input.MAX_DOCX_UNCOMPRESSED_BYTES",
        10,
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<document>content</document>")

    with pytest.raises(ValueError, match="conteúdo interno"):
        validate_resume_file("resume.docx", buffer.getvalue(), 1024)


def test_docx_with_excessive_compression_ratio_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(
        "jobmatch.services.profile_input.MAX_DOCX_COMPRESSION_RATIO",
        2,
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "A" * 1000)

    with pytest.raises(ValueError, match="compactação insegura"):
        validate_resume_file("resume.docx", buffer.getvalue(), 1024)
