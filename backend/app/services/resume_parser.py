"""In-memory PDF validation and text extraction for uploaded resumes."""

from collections.abc import Iterator
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader
from pypdf.errors import PdfReadError


class ResumeParsingError(ValueError):
    """Raised when an uploaded document cannot be safely read as a resume."""


MAX_DOCX_UNCOMPRESSED_SIZE = 25 * 1024 * 1024
OLE_COMPOUND_FILE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def extract_resume_text(pdf_bytes: bytes) -> tuple[int, str]:
    """Return the number of pages and combined text from a PDF byte string.

    The PDF is opened from memory and is never written to disk.
    """
    if not pdf_bytes:
        raise ResumeParsingError("The uploaded file is empty.")

    if not pdf_bytes.startswith(b"%PDF-"):
        raise ResumeParsingError("The uploaded file is not a valid PDF.")

    try:
        reader = PdfReader(BytesIO(pdf_bytes), strict=True)
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except (PdfReadError, ValueError):
                decrypted = 0
            if not decrypted:
                raise ResumeParsingError(
                    "Password-protected PDFs are not supported."
                )

        page_text = [page.extract_text() or "" for page in reader.pages]
    except ResumeParsingError:
        raise
    except Exception as error:
        raise ResumeParsingError("The PDF is invalid or corrupted.") from error

    extracted_text = "\n".join(text.strip() for text in page_text).strip()
    if not extracted_text:
        raise ResumeParsingError("The PDF contains no extractable text.")

    return len(page_text), extracted_text


def extract_docx_text(docx_bytes: bytes) -> str:
    """Return readable text from paragraphs, tables, headers, and footers.

    DOCX files are ZIP packages. Validate package structure and its expanded
    size before python-docx opens it to reduce exposure to malformed archives
    and highly compressed files.
    """
    if not docx_bytes:
        raise ResumeParsingError("The uploaded file is empty.")

    if docx_bytes.startswith(OLE_COMPOUND_FILE_SIGNATURE):
        raise ResumeParsingError(
            "Password-protected or legacy Office documents are not supported."
        )

    try:
        with ZipFile(BytesIO(docx_bytes)) as archive:
            members = archive.infolist()
            uncompressed_size = sum(item.file_size for item in members)
            if uncompressed_size > MAX_DOCX_UNCOMPRESSED_SIZE:
                raise ResumeParsingError(
                    "The DOCX document expands beyond the allowed size."
                )

            member_names = {item.filename for item in members}
            if (
                "[Content_Types].xml" not in member_names
                or "word/document.xml" not in member_names
            ):
                raise ResumeParsingError("The uploaded file is not a valid DOCX document.")
            if archive.testzip() is not None:
                raise ResumeParsingError("The DOCX document is corrupted.")

        document = Document(BytesIO(docx_bytes))
    except ResumeParsingError:
        raise
    except (BadZipFile, PackageNotFoundError, KeyError, ValueError) as error:
        raise ResumeParsingError("The DOCX document is invalid or corrupted.") from error
    except Exception as error:
        raise ResumeParsingError("The DOCX document could not be read.") from error

    text_blocks: list[str] = []
    for block in _iter_docx_body_blocks(document):
        if hasattr(block, "text"):
            paragraph_text = block.text.strip()
            if paragraph_text:
                text_blocks.append(paragraph_text)
        else:
            for row in block.rows:
                cell_text = [
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                ]
                if cell_text:
                    text_blocks.append(" | ".join(cell_text))

    for section in document.sections:
        for part in (section.header, section.footer):
            for paragraph in part.paragraphs:
                paragraph_text = paragraph.text.strip()
                if paragraph_text and paragraph_text not in text_blocks:
                    text_blocks.append(paragraph_text)
            for table in part.tables:
                for row in table.rows:
                    cell_text = [
                        cell.text.strip() for cell in row.cells if cell.text.strip()
                    ]
                    if cell_text:
                        text_blocks.append(" | ".join(cell_text))

    extracted_text = "\n".join(text_blocks).strip()
    if not extracted_text:
        raise ResumeParsingError("The DOCX document contains no readable text.")

    return extracted_text


def _iter_docx_body_blocks(document: Document) -> Iterator[Paragraph | Table]:
    """Yield paragraphs and tables in the order they appear in the DOCX body."""
    body = document.element.body
    for child in body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, document)
        elif child.tag.endswith("}tbl"):
            yield Table(child, document)
