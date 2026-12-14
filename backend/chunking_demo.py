"""Show token-based chunking with a synthetic resume, without saving it."""

from app.services.text_chunker import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_OVERLAP,
    chunk_text,
    count_tokens,
)


FINAL_SECTION = (
    "FINAL RESUME SECTION: Education completed in 2024; "
    "certifications include cloud fundamentals and secure development."
)


def build_synthetic_resume() -> str:
    """Create enough synthetic resume text to exceed 600 model tokens."""
    technical_skills = [
        "Python 3.12",
        "C++",
        "C#",
        ".NET",
        "Node.js",
        "CI/CD",
        "FastAPI",
        "React",
        "PostgreSQL",
        "Docker",
        "Kubernetes",
        "AWS",
    ]
    lines = [
        "SYNTHETIC RESUME",
        "TECHNICAL SKILLS",
        "Skills include " + ", ".join(technical_skills) + ".",
        "PROFESSIONAL EXPERIENCE",
    ]
    lines.extend(
        f"- Project {index}: developed Python services, improved API reliability, "
        "reviewed code, and supported automated delivery with Docker and CI/CD."
        for index in range(1, 65)
    )
    lines.extend(
        [
            "EDUCATION",
            "Bachelor of Science in Computer Science, Example University, 2024.",
            "PROJECTS",
        ]
    )
    lines.extend(
        f"- Synthetic portfolio project {index}: created a React interface and "
        "connected it to a documented REST API backed by PostgreSQL."
        for index in range(1, 25)
    )
    lines.extend(
        [
            "CERTIFICATIONS",
            "Cloud fundamentals and secure software development, completed 2025.",
            FINAL_SECTION,
        ]
    )
    return "\n".join(lines)


def main() -> None:
    """Print chunk details and confirm the resume's final section is present."""
    resume_text = build_synthetic_resume()
    original_word_count = len(resume_text.split())
    original_token_count = count_tokens(resume_text)

    if original_token_count <= 600:
        raise RuntimeError(
            "The synthetic resume must exceed 600 tokens; update its sample text."
        )

    chunks = chunk_text(
        resume_text,
        chunk_size=DEFAULT_CHUNK_SIZE,
        overlap=DEFAULT_OVERLAP,
    )

    print("Synthetic resume chunking demo")
    print(f"Original character count: {len(resume_text)}")
    print(f"Original word count: {original_word_count}")
    print(f"Original token count: {original_token_count}")
    print(f"Chunk size: {DEFAULT_CHUNK_SIZE} content tokens")
    print(f"Overlap: {DEFAULT_OVERLAP} tokens")
    print(f"Total chunks: {len(chunks)}")

    for chunk in chunks:
        preview = " ".join(chunk.text.split())[:140]
        print(
            f"\nChunk {chunk.chunk_index}: token_count={chunk.token_count}, "
            f"start_token={chunk.start_token}, end_token={chunk.end_token}"
        )
        print(f"Preview: {preview}")

    final_section_in_last_chunk = FINAL_SECTION in chunks[-1].text
    print(f"\nFinal section included in last chunk: {final_section_in_last_chunk}")
    if not final_section_in_last_chunk:
        raise RuntimeError("Chunking did not include the final resume section.")


if __name__ == "__main__":
    main()
