"""Demonstrate embeddings for a synthetic multi-chunk resume."""

import time

import numpy as np

from app.ai.embedding_service import (
    get_embedding_settings,
    generate_document_embedding,
)
from app.services.text_chunker import chunk_text, get_tokenizer


def build_synthetic_resume() -> str:
    """Return resume-like text that is safely longer than one chunk."""
    sections = [
        "TECHNICAL SKILLS\nPython, FastAPI, PostgreSQL, Docker, AWS, and React.",
        "PROFESSIONAL EXPERIENCE",
    ]
    sections.extend(
        f"- Role item {index}: developed reliable Python APIs, improved testing, "
        "reviewed changes, and maintained documented services."
        for index in range(1, 55)
    )
    sections.extend(
        [
            "EDUCATION\nBachelor of Science in Computer Science, Example University.",
            "PROJECTS",
        ]
    )
    sections.extend(
        f"- Synthetic project {index}: built a small application using React, "
        "REST APIs, PostgreSQL, and automated tests."
        for index in range(1, 25)
    )
    sections.append(
        "CERTIFICATIONS\nCloud fundamentals and secure software development."
    )
    return "\n".join(sections)


def main() -> None:
    """Compare cold and cached embedding runs on the same synthetic resume."""
    resume_text = build_synthetic_resume()
    settings = get_embedding_settings()
    first_started_at = time.perf_counter()
    first_result = generate_document_embedding(resume_text, settings=settings)
    first_elapsed_seconds = time.perf_counter() - first_started_at

    second_started_at = time.perf_counter()
    result = generate_document_embedding(resume_text, settings=settings)
    second_elapsed_seconds = time.perf_counter() - second_started_at

    if result.chunk_count < 2:
        raise RuntimeError("Synthetic resume should generate multiple chunks.")

    tokenizer = get_tokenizer(
        local_files_only=settings.local_files_only,
        model_name=settings.model_name,
        model_max_length=settings.max_sequence_length,
    )
    chunks = chunk_text(
        resume_text,
        chunk_size=settings.chunk_size,
        overlap=settings.chunk_overlap,
        tokenizer=tokenizer,
        max_sequence_length=settings.max_sequence_length,
    )
    encoded_chunk_lengths = [
        len(
            tokenizer(
                chunk.text,
                add_special_tokens=True,
                truncation=False,
                verbose=False,
            )["input_ids"]
        )
        for chunk in chunks
    ]

    if len(chunks) != result.chunk_count:
        raise RuntimeError("Demo chunking did not match embedding chunk count.")
    if max(encoded_chunk_lengths) > settings.max_sequence_length:
        raise RuntimeError("A chunk exceeded the model sequence length.")

    print(f"Model name: {result.model_name}")
    print(f"Execution device: {result.device}")
    print(f"First execution including model load: {first_elapsed_seconds:.2f} seconds")
    print(f"Second execution using cached model: {second_elapsed_seconds:.2f} seconds")
    print(f"Total original tokens: {result.original_token_count}")
    print(f"Total chunks: {result.chunk_count}")
    print(f"Maximum encoded chunk tokens (with special tokens): {max(encoded_chunk_lengths)}")
    print(f"Minimum encoded chunk tokens (with special tokens): {min(encoded_chunk_lengths)}")
    print(f"Chunk embedding matrix shape: {result.chunk_embeddings.shape}")
    print(f"Document embedding shape: {result.document_embedding.shape}")
    print(f"Document vector norm: {np.linalg.norm(result.document_embedding):.6f}")
    print(f"Embedding dimension: {result.embedding_dimension}")
    print(
        "First and second run dimensions match: "
        f"{first_result.embedding_dimension == result.embedding_dimension}"
    )


if __name__ == "__main__":
    main()
