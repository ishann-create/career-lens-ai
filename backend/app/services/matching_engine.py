"""Internal computation for transparent resume-job alignment."""
from dataclasses import dataclass
import re
from app.ai.embedding_service import EmbeddingServiceError, generate_document_embedding
from app.services.job_analyzer import analyze_job_description
from app.services.natural_requirements import infer_requirements
from app.services.resume_processor import ProcessedResume
from app.services.scoring_service import calculate_weighted_score, cosine_similarity, semantic_score_component
from app.services.skill_extractor import extract_skills

_PERSONAL_LINE = re.compile(r"(?im)^\s*(?:name|email|e-mail|phone|mobile|address|date of birth|dob|age|gender|nationality|linkedin)\s*[:|].*$")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d ().-]{7,}\d)(?!\w)")

@dataclass(frozen=True)
class MatchResult:
    """Matching output without exposing resume text or vector values."""
    filename: str; job_title: str | None; overall_score: float | None; score_status: str; scoring_version: str
    candidate_skills: list[str]; required_skills: list[str]; preferred_skills: list[str]; unclassified_skills: list[str]
    matched_required_skills: list[str]; missing_required_skills: list[str]
    matched_preferred_skills: list[str]; missing_preferred_skills: list[str]
    matched_unclassified_skills: list[str]; missing_unclassified_skills: list[str]
    additional_candidate_skills: list[str]; total_matched_unique_skills: int
    required_skill_coverage: float | None; preferred_skill_coverage: float | None
    semantic_similarity: float | None; semantic_component: float | None
    effective_weights: dict[str, float]; weighted_contributions: dict[str, float]
    required_min_years: float | None; required_max_years: float | None
    model_name: str; dimension: int | None; resume_chunks: int | None; job_chunks: int | None
    embedding_available: bool; warnings: list[str]; disclaimer: str

def _redact_personal_text(text: str) -> str:
    """Remove common personal identifiers before semantic embedding."""
    text = _PERSONAL_LINE.sub(" ", text)
    return _PHONE.sub(" ", _URL.sub(" ", _EMAIL.sub(" ", text)))

def _coverage(matched: set[str], total: set[str]) -> float | None:
    return round(len(matched) / len(total) * 100, 2) if total else None

def analyze_resume_job_match(resume: ProcessedResume, job_description: str,
                             job_title: str | None = None, *,
                             job_ai_consent: bool = False) -> MatchResult:
    """Compare canonical skill sets and optional document embeddings."""
    job = analyze_job_description(job_description, job_title)
    candidate = set(extract_skills(resume.cleaned_text)["all_skills"])
    required, preferred, unclassified = map(set, (job.required_skills, job.preferred_skills, job.unclassified_skills))
    inferred, warnings = infer_requirements(
        _redact_personal_text(job_description), unclassified, job_ai_consent
    )
    for skill, label in inferred.items():
        (required if label == "required" else preferred).add(skill)
        unclassified.discard(skill)
    mr, mp, mu = candidate & required, candidate & preferred, candidate & unclassified
    job_skills = required | preferred | unclassified
    req_score, pref_score = _coverage(mr, required), _coverage(mp, preferred)
    resume_embedding = None
    if job.embedding_result is not None:
        try:
            resume_embedding = generate_document_embedding(_redact_personal_text(resume.cleaned_text))
        except (EmbeddingServiceError, ValueError):
            warnings.append("Resume semantic embedding was unavailable; skill matching is still reported.")
    else:
        warnings.append("Job semantic embedding was unavailable; skill matching is still reported.")
    similarity = semantic = None
    if resume_embedding is not None and job.embedding_result is not None:
        try:
            similarity = cosine_similarity(resume_embedding.document_embedding, job.embedding_result.document_embedding,
                                           job.embedding_result.embedding_dimension)
            semantic = semantic_score_component(similarity)
        except (ValueError, TypeError, FloatingPointError):
            warnings.append("Semantic similarity could not be calculated from the available embeddings.")
    score = calculate_weighted_score(req_score, pref_score, semantic)
    overall, status = score["overall_score"], str(score["score_status"])
    if req_score is None and pref_score is None:
        overall, status = None, "insufficient_requirements"
        warnings.append("No classified required or preferred skills were found; an overall score is unavailable.")
    elif status != "complete":
        warnings.append("The overall score is partial because one or more components were unavailable.")
    je = job.embedding_result
    sort = lambda values: sorted(values, key=str.casefold)
    return MatchResult(
        resume.filename, job.job_title, overall, status, "v1", sort(candidate), sort(required), sort(preferred), sort(unclassified),
        sort(mr), sort(required-candidate), sort(mp), sort(preferred-candidate), sort(mu), sort(unclassified-candidate),
        sort(candidate-job_skills), len(candidate & job_skills), req_score, pref_score, similarity, semantic,
        score["effective_weights"], score["weighted_contributions"], job.experience_min, job.experience_max,
        job.embedding_model_name, je.embedding_dimension if je else None,
        resume_embedding.chunk_count if resume_embedding else None, je.chunk_count if je else None,
        similarity is not None, warnings,
        "This is a heuristic job-description alignment score, not an official ATS score or a hiring probability.")
