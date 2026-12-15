from pathlib import Path

import pytest
from docx import Document

from jobmatch.services.resume_parser import extract_resume_text


def test_extract_docx_paragraphs_and_tables(tmp_path: Path) -> None:
    document = Document()
    document.add_paragraph("Experiência profissional")
    document.add_paragraph("Desenvolvimento de APIs em Python.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Docker"
    table.cell(0, 1).text = "Linux"
    file_path = tmp_path / "resume.docx"
    document.save(file_path)

    result = extract_resume_text(file_path)

    assert "Experiência profissional" in result
    assert "Python" in result
    assert "Docker | Linux" in result


def test_extract_pdf_text_with_pdfplumber_mock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePage:
        def extract_text(self) -> str:
            return "Currículo de teste\nExperiência com Python"

    class FakePdf:
        pages = [FakePage()]

        def __enter__(self) -> "FakePdf":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    file_path = tmp_path / "resume.pdf"
    file_path.write_bytes(b"%PDF-1.7 test")
    monkeypatch.setattr(
        "jobmatch.services.resume_parser.pdfplumber.open",
        lambda _path: FakePdf(),
    )

    result = extract_resume_text(file_path)

    assert "Experiência com Python" in result


def test_scanned_pdf_without_extractable_text_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePage:
        def extract_text(self) -> None:
            return None

    class FakePdf:
        pages = [FakePage()]

        def __enter__(self) -> "FakePdf":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    file_path = tmp_path / "scanned.pdf"
    file_path.write_bytes(b"%PDF-1.7 test")
    monkeypatch.setattr(
        "jobmatch.services.resume_parser.pdfplumber.open",
        lambda _path: FakePdf(),
    )

    with pytest.raises(ValueError, match="digitalizados"):
        extract_resume_text(file_path)


def test_unsupported_resume_extension_is_rejected(tmp_path: Path) -> None:
    file_path = tmp_path / "resume.txt"
    file_path.write_text("Python", encoding="utf-8")

    with pytest.raises(ValueError, match="PDF ou DOCX"):
        extract_resume_text(file_path)
