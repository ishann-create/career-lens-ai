"""Unit and endpoint tests for explicit technical skill extraction."""

import asyncio
from io import BytesIO

import httpx
import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.main import app
from workspace_auth import configure_workspace_client


@pytest.fixture(autouse=True)
def authenticated_upload_context(authenticated_workspace):
    """Run API tests with a valid synthetic user and CSRF proof."""
from app.services.skill_extractor import (
    SKILL_CATEGORIES,
    SkillDictionaryError,
    extract_skills,
    load_skill_dictionary,
    validate_skill_dictionary,
)


def empty_dictionary() -> dict[str, list[dict[str, object]]]:
    """Create a structurally complete but empty catalog for validation tests."""
    return {category: [] for category in SKILL_CATEGORIES}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Python developer", ["Python"]),
        (
            "Python, React, FastAPI, PostgreSQL, AWS, Docker and Git",
            ["AWS", "Docker", "FastAPI", "Git", "PostgreSQL", "Python", "React"],
        ),
        ("PYTHON and rEaCt", ["Python", "React"]),
        (
            "python3, js, reactjs, postgres, k8s, sklearn",
            [
                "JavaScript",
                "Kubernetes",
                "PostgreSQL",
                "Python",
                "React",
                "Scikit-learn",
            ],
        ),
        ("RESTful APIs with Microsoft SQL Server", ["Microsoft SQL Server", "REST APIs"]),
        ("Python Python3 PYTHON", ["Python"]),
        ("", []),
        (" \t\n ", []),
        ("Experienced communicator and collaborative teammate", []),
        (
            "C++, C#, .NET, Node.js, Next.js and CI/CD",
            [".NET", "C#", "C++", "CI/CD", "Next.js", "Node.js"],
        ),
        ("Python 3.12", ["Python"]),
        ("JavaScript only", ["JavaScript"]),
        ("Java only", ["Java"]),
        ("SQL, MySQL and NoSQL", ["MySQL", "SQL"]),
        ("GitHub Actions; GitHub", ["GitHub", "GitHub Actions"]),
        ("GitHub", ["GitHub"]),
        ("Skills: C, C++, and C# programming", ["C", "C#", "C++"]),
        ("React and React Native", ["React", "React Native"]),
        ("Go programming and R language", ["Go", "R"]),
        ("golang", ["Go"]),
        ("Languages: Go, C and R", ["C", "Go", "R"]),
        ("I go to work and read about r values", []),
        (
            "https://python.example.com and python@example.com",
            [],
        ),
        ("python.example.com/resume", []),
        ("git://github.com/python", []),
    ],
)
def test_extract_skills_examples(text: str, expected: list[str]):
    result = extract_skills(text)
    assert result["all_skills"] == expected
    assert result["total_skills"] == len(expected)


@pytest.mark.parametrize("heading", ["Required skills:", "Preferred skills:"])
def test_standalone_r_is_recognized_inside_a_labeled_skill_list(heading: str):
    result = extract_skills(f"{heading}\n- R\n- Python")

    assert result["all_skills"] == ["Python", "R"]


def test_skills_are_returned_in_all_categories():
    result = extract_skills("Python, React, FastAPI, PostgreSQL, AWS, Docker, Git")

    assert tuple(result["skills"]) == SKILL_CATEGORIES
    assert result["skills"]["programming_languages"] == ["Python"]
    assert result["skills"]["frontend"] == ["React"]
    assert result["skills"]["backend"] == ["FastAPI"]
    assert result["skills"]["databases"] == ["PostgreSQL"]
    assert result["skills"]["cloud"] == ["AWS"]
    assert result["skills"]["devops"] == ["Docker"]
    assert result["skills"]["tools"] == ["Git"]
    assert result["skills"]["ai_ml"] == []


def test_dictionary_has_expected_size_and_load_is_cached():
    dictionary = load_skill_dictionary()
    canonical_skill_count = sum(len(skills) for skills in dictionary.values())

    assert 120 <= canonical_skill_count <= 150
    assert load_skill_dictionary() is dictionary


def test_dictionary_validation_rejects_alias_conflicts():
    dictionary = empty_dictionary()
    dictionary["programming_languages"] = [
        {"name": "First Skill", "aliases": ["shared alias"]},
        {"name": "Second Skill", "aliases": ["SHARED ALIAS"]},
    ]

    with pytest.raises(SkillDictionaryError, match="conflicts"):
        validate_skill_dictionary(dictionary)


def test_dictionary_validation_rejects_missing_categories():
    dictionary = empty_dictionary()
    dictionary.pop("frontend")

    with pytest.raises(SkillDictionaryError, match="exactly"):
        validate_skill_dictionary(dictionary)


def test_output_order_and_unique_counts_are_deterministic():
    first = extract_skills("React, Python, React Native, Python3")
    second = extract_skills("Python3, React Native, Python, React")

    assert first == second
    assert first["total_skills"] == len(first["all_skills"]) == 3


def make_pdf(text: str) -> bytes:
    """Create a synthetic text PDF for endpoint integration checks."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): writer._add_object(font)}
            ),
            NameObject("/ProcSet"): ArrayObject(
                [NameObject("/PDF"), NameObject("/Text")]
            ),
        }
    )
    page[NameObject("/Contents")] = writer._add_object(DecodedStreamObject())
    stream = page["/Contents"].get_object()
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream.set_data(f"BT /F1 12 Tf 10 100 Td ({safe_text}) Tj ET".encode())
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def make_docx(text: str) -> bytes:
    """Create a synthetic DOCX with one paragraph in memory."""
    document = Document()
    document.add_paragraph(text)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def post_resume(filename: str, content: bytes, content_type: str) -> httpx.Response:
    """Submit a synthetic document to the extraction API."""
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            configure_workspace_client(client)
            return await client.post(
                "/api/v1/resumes/extract",
                files={"file": (filename, content, content_type)},
            )

    return asyncio.run(send_request())


def test_pdf_api_extracts_skills_from_cleaned_text_and_preserves_text_fields():
    raw_text = "Python   and React Native"
    response = post_resume("skills.pdf", make_pdf(raw_text), "application/pdf")

    assert response.status_code == 200
    body = response.json()
    assert body["extracted_text"] == raw_text
    assert body["cleaned_text"] == "Python and React Native"
    assert body["skills"]["programming_languages"] == ["Python"]
    assert body["skills"]["mobile_development"] == ["React Native"]
    assert body["all_skills"] == ["Python", "React Native"]
    assert body["total_skills"] == 2


def test_docx_api_extracts_skills_and_preserves_null_page_count():
    content_type = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    raw_text = "Python   and React Native"
    response = post_resume("skills.docx", make_docx(raw_text), content_type)

    assert response.status_code == 200
    body = response.json()
    assert body["page_count"] is None
    assert body["extracted_text"] == raw_text
    assert body["cleaned_text"] == "Python and React Native"
    assert body["all_skills"] == ["Python", "React Native"]
    assert body["total_skills"] == 2
