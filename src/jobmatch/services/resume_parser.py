"""Local text extraction from PDF and DOCX resumes."""

from pathlib import Path

import pdfplumber
from docx import Document

MAX_RESUME_PAGES = 100
MAX_EXTRACTED_RESUME_CHARS = 2_000_000


def extract_resume_text(file_path: Path) -> str:
    """Extract readable text from a previously validated PDF or DOCX file."""
    suffix = file_path.suffix.lower()

    if suffix == ".pdf":
        try:
            with pdfplumber.open(file_path) as pdf:
                if len(pdf.pages) > MAX_RESUME_PAGES:
                    raise ValueError("O PDF excede o limite de páginas permitido.")
                text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        except ValueError:
            raise
        except Exception as exc:
            message = (
                "Não foi possível ler o PDF. Verifique se o arquivo não está "
                "protegido ou corrompido."
            )
            raise ValueError(message) from exc
    elif suffix == ".docx":
        try:
            document = Document(file_path)
            paragraphs = [
                paragraph.text
                for paragraph in document.paragraphs
                if paragraph.text.strip()
            ]
            table_rows = [
                " | ".join(cell.text.strip() for cell in row.cells)
                for table in document.tables
                for row in table.rows
            ]
            text = "\n".join([*paragraphs, *table_rows])
        except Exception as exc:
            message = (
                "Não foi possível ler o DOCX. Verifique se o arquivo não está "
                "corrompido."
            )
            raise ValueError(message) from exc
    else:
        raise ValueError("Formato não suportado para extração. Use PDF ou DOCX.")

    normalized = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if len(normalized) > MAX_EXTRACTED_RESUME_CHARS:
        raise ValueError("O texto extraído do currículo excede o limite permitido.")
    if not normalized:
        raise ValueError(
            "Nenhum texto foi encontrado no currículo. PDFs digitalizados precisam de OCR, "
            "que ainda não está habilitado."
        )
    return normalized
