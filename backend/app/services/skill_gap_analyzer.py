"""Structured, rule-based skill gap analysis with optional foundations."""
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from app.services.matching_engine import MatchResult
from app.services.skill_extractor import SKILL_CATEGORIES, SKILL_DICTIONARY_PATH

PREREQUISITES_PATH = Path(__file__).resolve().parent.parent / "data" / "skill_prerequisites.json"

class SkillPrerequisiteError(ValueError):
    """Raised when prerequisite data is malformed or references invalid skills."""


def _canonical_catalog() -> dict[str, str]:
    try:
        content = json.loads(SKILL_DICTIONARY_PATH.read_text(encoding="utf-8-sig"))
        return {skill["name"].casefold(): skill["name"]
                for skills in content.values() for skill in skills}
    except (OSError, json.JSONDecodeError, TypeError, KeyError) as error:
        raise SkillPrerequisiteError("The skill catalog could not be read.") from error


def validate_prerequisites(data: Any, catalog: dict[str, str] | None = None) -> dict[str, list[str]]:
    """Validate canonical skill names, duplicates, self-links, and cycles."""
    if not isinstance(data, dict):
        raise SkillPrerequisiteError("Prerequisites must be a JSON object.")
    names = catalog or _canonical_catalog()
    normalized: dict[str, list[str]] = {}
    for target, foundations in data.items():
        if not isinstance(target, str) or target.casefold() not in names:
            raise SkillPrerequisiteError(f"Unknown prerequisite target: {target}.")
        if not isinstance(foundations, list) or any(not isinstance(item, str) for item in foundations):
            raise SkillPrerequisiteError(f"Foundations for {target} must be a list of skill names.")
        canonical_target = names[target.casefold()]
        resolved = []
        for item in foundations:
            if item.casefold() not in names:
                raise SkillPrerequisiteError(f"Unknown foundation skill: {item}.")
            canonical = names[item.casefold()]
            if canonical.casefold() == canonical_target.casefold():
                raise SkillPrerequisiteError(f"{canonical_target} cannot depend on itself.")
            if canonical in resolved:
                raise SkillPrerequisiteError(f"Duplicate foundation {canonical} for {canonical_target}.")
            resolved.append(canonical)
        normalized[canonical_target] = resolved

    visiting: set[str] = set()
    visited: set[str] = set()
    def visit(skill: str) -> None:
        if skill in visiting:
            raise SkillPrerequisiteError("Prerequisite relationships contain a cycle.")
        if skill in visited:
            return
        visiting.add(skill)
        for foundation in normalized.get(skill, []):
            visit(foundation)
        visiting.remove(skill)
        visited.add(skill)
    for skill in normalized:
        visit(skill)
    return normalized


@lru_cache(maxsize=1)
def load_prerequisites() -> dict[str, list[str]]:
    """Read and validate prerequisite relationships once per process."""
    try:
        data = json.loads(PREREQUISITES_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as error:
        raise SkillPrerequisiteError("The prerequisite dictionary could not be read.") from error
    return validate_prerequisites(data)


def _learning_order(gaps: Iterable[str], detected: set[str], dependencies: dict[str, list[str]]) -> list[str]:
    """Return missing foundations before targets without repeating skills."""
    order: list[str] = []
    added: set[str] = set()
    def add(skill: str, stack: set[str]) -> None:
        if skill in detected or skill in added:
            return
        if skill in stack:
            raise SkillPrerequisiteError("Prerequisite relationships contain a cycle.")
        stack.add(skill)
        for dependency in sorted(dependencies.get(skill, []), key=str.casefold):
            add(dependency, stack)
        stack.remove(skill)
        added.add(skill)
        order.append(skill)
    for skill in gaps:
        add(skill, set())
    return order


def analyze_skill_gaps(match: MatchResult, prerequisites: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Build gap priorities, strengths, category coverage, and learning order."""
    catalog = _canonical_catalog()
    dependencies = validate_prerequisites(prerequisites, catalog) if prerequisites is not None else load_prerequisites()
    categories = {skill: category for category, values in json.loads(SKILL_DICTIONARY_PATH.read_text(encoding="utf-8-sig")).items() for skill in [item["name"] for item in values]}
    candidate = set(match.candidate_skills)
    required, preferred, unclassified = map(set, (match.required_skills, match.preferred_skills, match.unclassified_skills))
    missing_required, missing_preferred = required-candidate, preferred-candidate
    missing_unclear = unclassified-candidate
    def item(skill: str, priority: str, requirement: str) -> dict[str, Any]:
        foundations = dependencies.get(skill, [])
        already = sorted(set(foundations) & candidate, key=str.casefold)
        return {"skill": skill, "category": categories[skill], "priority": priority,
                "requirement_type": requirement,
                "reason": f"{requirement.title()} by the job description and not detected in the resume. This does not establish whether the candidate knows the skill.",
                "suggested_foundations": foundations,
                "foundations_already_detected": already,
                "foundations_not_detected": sorted(set(foundations)-candidate, key=str.casefold)}
    high = [item(skill, "high", "required") for skill in sorted(missing_required, key=str.casefold)]
    medium = [item(skill, "medium", "preferred") for skill in sorted(missing_preferred, key=str.casefold)]
    review = [item(skill, "review", "unclear") for skill in sorted(missing_unclear, key=str.casefold)]
    strengths = sorted(candidate & (required | preferred | unclassified), key=str.casefold)
    strengths = list(dict.fromkeys(strengths))
    job_skills = required | preferred | unclassified
    category_analysis = {}
    for category in SKILL_CATEGORIES:
        total = {skill for skill in job_skills if categories[skill] == category}
        matched = total & candidate
        category_analysis[category] = {"total_job_skills": len(total),
            "matched_skills": sorted(matched, key=str.casefold),
            "missing_skills": sorted(total-candidate, key=str.casefold),
            "coverage_percentage": round(100*len(matched)/len(total), 2) if total else None}
    learning_targets = (sorted(missing_required, key=str.casefold) + sorted(missing_preferred, key=str.casefold))
    return {"summary": {"total_required_skills": len(required), "matched_required_count": len(required & candidate),
        "missing_required_count": len(missing_required), "total_preferred_skills": len(preferred),
        "matched_preferred_count": len(preferred & candidate), "missing_preferred_count": len(missing_preferred),
        "unclassified_gap_count": len(missing_unclear),
        "total_unique_missing_skills": len(missing_required | missing_preferred | missing_unclear),
        "relevant_strengths_count": len(strengths), "additional_skills_count": len(match.additional_candidate_skills)},
        "high_priority": high, "medium_priority": medium, "review_priority": review,
        "relevant_strengths": strengths, "additional_skills": match.additional_candidate_skills,
        "category_analysis": category_analysis, "suggested_learning_order": _learning_order(learning_targets, candidate, dependencies),
        "limitations": ["A missing resume mention does not prove missing knowledge.",
                        "Foundations are suggested learning relationships, not employer requirements.",
                        "Skill recognition depends on the current dictionary and may miss synonyms."]}



