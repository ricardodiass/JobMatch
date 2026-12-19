"""Validation and local storage helpers for profile imports."""

import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx"}
MAX_DOCX_ENTRIES = 1000
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_DOCX_COMPRESSION_RATIO = 200
GITHUB_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


def normalize_github_profile_url(value: str) -> str:
    """Validate and normalize a public GitHub profile URL."""
    candidate = value.strip()
    parsed = urlparse(candidate)

    if parsed.scheme != "https" or parsed.hostname != "github.com":
        raise ValueError("Informe um link HTTPS de perfil do GitHub.")

    segments = [part for part in parsed.path.split("/") if part]
    if (
        len(segments) != 1
        or parsed.query
        or parsed.fragment
        or not GITHUB_USERNAME_PATTERN.fullmatch(segments[0])
    ):
        raise ValueError("Informe um endereço válido de perfil do GitHub, não de repositório.")

    return f"https://github.com/{segments[0]}"


def validate_resume_file(filename: str, content: bytes, max_size_bytes: int) -> str:
    """Validate extension, size and basic file signature for PDF/DOCX uploads."""
    suffix = Path(filename).suffix.lower()

    if suffix not in ALLOWED_RESUME_EXTENSIONS:
        raise ValueError("Formato inválido. Envie um arquivo PDF ou DOCX.")
    if not content:
        raise ValueError("O arquivo enviado está vazio.")
    if len(content) > max_size_bytes:
        raise ValueError("O currículo excede o limite de tamanho configurado.")
    if suffix == ".pdf" and not content.startswith(b"%PDF-"):
        raise ValueError("O conteúdo enviado não parece ser um PDF válido.")

    if suffix == ".docx":
        try:
            with ZipFile(BytesIO(content)) as archive:
                entries = archive.infolist()
                if len(entries) > MAX_DOCX_ENTRIES:
                    raise ValueError("O arquivo DOCX contém arquivos internos demais.")
                total_uncompressed = sum(entry.file_size for entry in entries)
                if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise ValueError("O conteúdo interno do DOCX excede o limite permitido.")
                if any(
                    entry.file_size > 0
                    and (
                        entry.compress_size == 0
                        or entry.file_size / entry.compress_size > MAX_DOCX_COMPRESSION_RATIO
                    )
                    for entry in entries
                ):
                    raise ValueError("O DOCX apresenta uma taxa de compactação insegura.")
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("O arquivo DOCX não contém um documento Word válido.")
        except (BadZipFile, OSError) as exc:
            raise ValueError("O arquivo DOCX está corrompido ou é inválido.") from exc

    return suffix


def store_resume(content: bytes, suffix: str, storage_dir: Path) -> str:
    """Store a resume using a generated filename, never trusting the user filename."""
    resume_dir = storage_dir / "resumes"
    resume_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{suffix}"
    (resume_dir / stored_name).write_bytes(content)
    return stored_name
