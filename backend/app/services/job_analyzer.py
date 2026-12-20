"""Rule-based analysis of job descriptions with optional text embeddings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.services.skill_extractor import (
    SkillMention,
    extract_skills,
    find_skill_mentions,
)
from app.services.text_chunker import MODEL_NAME
from app.services.text_preprocessor import clean_resume_text

if TYPE_CHECKING:
    from app.ai.embedding_service import DocumentEmbeddingResult


_QUALIFICATION_ROW = re.compile(
    r"^(?:(?:strong|solid|proven|practical|hands-on|professional|working|good|excellent|basic)\s+)*"
    r"(?:(?:\d+\+?\s+years?\s+(?:of\s+)?)?experience|proficiency|knowledge|"
    r"understanding|familiarity|expertise|proficient|skilled|ability to|comfortable with)\b",
    re.I,
)
_REQUIRED_HEADING = re.compile(
    r"^(?:what you(?:['’]ll| will) (?:bring|need)|what we(?:['’]re| are) looking for|"
    r"what we are looking for in you|basic qualifications|key requirements|"
    r"technical requirements|must[- ]have qualifications)$|"
    r"^(?:required(?:\s+(?:skills|qualifications|experience))?|"
    r"minimum\s+qualifications?|requirements?|essential(?:\s+skills?)?|"
    r"mandatory(?:\s+skills?)?|"
    r"must[- ]have(?:\s+skills)?)\s*:?$",
    re.IGNORECASE,
)
_PREFERRED_HEADING = re.compile(
    r"^(?:nice[- ]to[- ]have(?:s| skills| qualifications)?|bonus points|"
    r"additional skills that you might also bring)$|"
    r"^(?:preferred(?:\s+(?:skills|qualifications|experience))?|"
    r"nice\s+to\s+have|bonus|optional|added\s+advantage|desirable|"
    r"plus(?:\s+skills?)?|bonus(?:\s+skills?)?|"
    r"optional(?:\s+skills?)?|desirable(?:\s+skills?)?)\s*:?$",
    re.IGNORECASE,
)
_BULLET_PREFIX = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+")
_REQUIRED_CUE = re.compile(
    r"\b(?:required(?:\s+(?:skills?|qualifications?|experience))?|"
    r"must[- ]have|mandatory|essential|minimum\s+qualifications?|"
    r"requirements?)\b",
    re.IGNORECASE,
)
_PREFERRED_CUE = re.compile(
    r"\b(?:preferred(?:\s+(?:skills?|qualifications?|experience))?|"
    r"nice\s+to\s+have|bonus|optional|added\s+advantage|"
    r"desirable|plus)\b",
    re.IGNORECASE,
)
_NEGATED_CUE = re.compile(
    r"\b(?:(?:is|are|was|were)\s+)?(?:not|never)\s+(?:a\s+)?"
    r"(?:required|mandatory|essential|"
    r"preferred|desirable)\b|\bnot\s+(?:a\s+)?requirement\b",
    re.IGNORECASE,
)
_NEGATED_CONTRACTION_CUE = re.compile(
    r"\b(?:isn't|aren't|wasn't|weren't)\s+(?:a\s+)?"
    r"(?:required|mandatory|essential|preferred|desirable)\b",
    re.IGNORECASE,
)
_TITLE_HEADING = re.compile(r"^(?:job\s+title|position|role)\s*:\s*(.+)$", re.I)
_TITLE_WORD = re.compile(
    r"\b(?:developer|engineer|architect|analyst|designer|manager|"
    r"consultant|scientist|administrator|specialist|lead|intern|"
    r"director|technician|programmer|officer|coordinator)\b",
    re.IGNORECASE,
)
_EXPERIENCE_HEADING = re.compile(
    r"^(?:overall\s+)?experience(?:\s+requirements?)?\s*:?$",
    re.IGNORECASE,
)
_EXPERIENCE_AMOUNT = re.compile(
    r"(?<![\w.])(?P<first>\d+(?:\.\d+)?)\s*"
    r"(?:(?P<separator>[-\u2010-\u2015\u2212]|to)\s*(?P<second>\d+(?:\.\d+)?)|"
    r"(?P<plus>\+))?\s*(?P<unit>years?|months?)\b",
    re.IGNORECASE,
)
_ZERO_EXPERIENCE = re.compile(
    r"\bno\s+(?:(?:prior|previous|professional|work)\s+){0,2}"
    r"experience\s+(?:is\s+)?required\b|"
    r"\bfreshers?\s+(?:are\s+)?welcome\b|\bwelcome\s+freshers?\b|"
    r"\bopen\s+to\s+freshers?\b",
    re.IGNORECASE,
)
_EXPERIENCE_FALSE_CONTEXT = re.compile(
    r"\b(?:salary|notice\s+period|contract(?:\s+duration)?|"
    r"team\s+size|company\s+age|founded|years?\s+old)\b",
    re.IGNORECASE,
)
_EXPERIENCE_MINIMUM_PREFIX = re.compile(
    r"\b(?:minimum|min\.?|at\s+least)\s+(?:of\s+)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class JobAnalysisResult:
    """In-memory analysis output, including vectors for future matching."""

    job_title: str | None
    job_description: str
    cleaned_job_description: str
    skills: dict[str, list[str]]
    all_skills: list[str]
    total_skills: int
    required_skills: list[str]
    preferred_skills: list[str]
    unclassified_skills: list[str]
    experience_min: float | None
    experience_max: float | None
    embedding_model_name: str
    embedding_result: DocumentEmbeddingResult | None


def _resolve_job_title(
    description: str,
    supplied_title: str | None,
) -> str | None:
    """Use the supplied title or recognize a title stated explicitly in text."""
    if supplied_title and supplied_title.strip():
        return supplied_title.strip()

    lines = [line.strip() for line in description.splitlines() if line.strip()]
    for line in lines:
        heading_match = _TITLE_HEADING.match(line)
        if heading_match and heading_match.group(1).strip():
            return heading_match.group(1).strip()

    if (
        lines
        and 2 <= len(lines[0].split()) <= 12
        and len(lines[0]) <= 100
        and _TITLE_WORD.search(lines[0])
    ):
        return lines[0]
    return None


def _line_requirement_cues(line: str) -> list[tuple[str | None, int, int]]:
    """Return requirement cues, marking explicitly negated cues as neutral."""
    cues: list[tuple[str | None, int, int]] = []
    negated_spans: list[tuple[int, int]] = []
    for match in [
        *_NEGATED_CUE.finditer(line),
        *_NEGATED_CONTRACTION_CUE.finditer(line),
    ]:
        cues.append((None, match.start(), match.end()))
        negated_spans.append((match.start(), match.end()))

    for kind, pattern in (
        ("required", _REQUIRED_CUE),
        ("preferred", _PREFERRED_CUE),
    ):
        for match in pattern.finditer(line):
            if any(
                match.start() < end and match.end() > start
                for start, end in negated_spans
            ):
                continue
            before_cue = line[max(0, match.start() - 35):match.start()]
            explicitly_negated = bool(
                re.search(r"\b(?:not|never)\s+(?:a\s+)?$", before_cue, re.I)
                or re.search(r"\bno\b[^;,.]{0,30}$", before_cue, re.I)
            )
            cues.append(
                (None if explicitly_negated else kind, match.start(), match.end())
            )
    return cues


def _classify_mention(
    line: str,
    mention: SkillMention,
    line_mentions: list[SkillMention],
    line_start: int,
    section_kind: str | None,
) -> str | None:
    """Classify a skill from nearby wording, then fall back to its bullet section."""
    line_skill_start = mention.start - line_start
    line_skill_end = mention.end - line_start
    line_clause, clause_start = _requirement_clause(
        line,
        line_skill_start,
        line_skill_end,
        line_mentions,
        line_start,
    )
    local_start = line_skill_start - clause_start
    local_end = line_skill_end - clause_start
    nearby_cues = []
    for kind, cue_start, cue_end in _line_requirement_cues(line_clause):
        distance = (
            local_start - cue_end
            if cue_end <= local_start
            else cue_start - local_end
            if cue_start >= local_end
            else 0
        )
        if distance <= 100:
            nearby_cues.append((distance, kind, cue_start, cue_end))

    # "Python is not required but preferred" explicitly makes the preference
    # the useful signal even though the negated requirement is closer.
    for _, kind, cue_start, _ in nearby_cues:
        between = line_clause[local_end:cue_start]
        has_negated_requirement_before_preference = any(
            previous_kind is None
            and local_end <= previous_start < previous_end <= cue_start
            and re.search(
                r"\bbut\b",
                line_clause[previous_end:cue_start],
                re.I,
            )
            for _, previous_kind, previous_start, previous_end in nearby_cues
        )
        if (
            kind == "preferred"
            and re.search(r"\bbut\b", between, re.I)
            and has_negated_requirement_before_preference
        ):
            return "preferred"

    if nearby_cues:
        _distance, kind, _start, _end = min(
            nearby_cues,
            key=lambda cue: (cue[0], 0 if cue[1] == "required" else 1),
        )
        if kind is not None:
            return kind
        return None
    return section_kind


def _requirement_clause(
    line: str,
    start: int,
    end: int,
    line_mentions: list[SkillMention],
    line_start: int,
) -> tuple[str, int]:
    """Split at sentences and contrasts that separate skill mentions."""
    boundaries = list(re.finditer(r";|(?<=[.!?])\s+", line))
    for contrast in re.finditer(r"\b(?:but|however|whereas|while)\b", line, re.I):
        mentions_before = any(
            mention.end - line_start <= contrast.start()
            for mention in line_mentions
        )
        mentions_after = any(
            mention.start - line_start >= contrast.end()
            for mention in line_mentions
        )
        if mentions_before and mentions_after:
            boundaries.append(contrast)
    boundaries.sort(key=lambda boundary: boundary.start())
    clause_start = 0
    clause_end = len(line)
    for boundary in boundaries:
        if boundary.end() <= start:
            clause_start = boundary.end()
        elif boundary.start() >= end:
            clause_end = boundary.start()
            break
    return line[clause_start:clause_end], clause_start


def classify_skill_requirements(
    cleaned_description: str,
    all_skills: list[str],
    skill_mentions: list[SkillMention] | None = None,
) -> tuple[list[str], list[str], list[str]]:
    """Split recognized skills into required, preferred, or unclassified lists."""
    if not all_skills:
        return [], [], []

    mentions = (
        skill_mentions
        if skill_mentions is not None
        else find_skill_mentions(cleaned_description)
    )
    observed_kinds: dict[str, set[str]] = {skill: set() for skill in all_skills}
    mentions_by_line: dict[int, list[SkillMention]] = {}
    for mention in mentions:
        line_start = cleaned_description.rfind("\n", 0, mention.start) + 1
        mentions_by_line.setdefault(line_start, []).append(mention)

    section_kind: str | None = None
    offset = 0
    for raw_line in cleaned_description.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        stripped_line = line.strip()
        # Match rendered headings and Markdown without changing mention offsets.
        heading = re.sub(r"^#{1,6}\s+", "", stripped_line).strip("*_: ")
        if _REQUIRED_HEADING.fullmatch(heading):
            section_kind = "required"
        elif _PREFERRED_HEADING.fullmatch(heading):
            section_kind = "preferred"
        elif stripped_line:
            row = mentions_by_line.get(offset, [])
            # A copied list can lose its bullets. Only carry the section
            # through rows made of skills and separators, never unrelated prose.
            residue = line
            for item in sorted(row, key=lambda m: m.start, reverse=True):
                residue = residue[:item.start-offset] + residue[item.end-offset:]
            plain_list = row and re.fullmatch(
                r"(?:[\s,;/|&+.*()–—-]|\band\b|\bor\b)*", residue, re.I
            )
            # An unknown technology between two known ones must not end a list.
            # Keep short labels only, stopping at unrelated headings or prose.
            unknown_label = (
                not row and len(heading.split()) <= 5
                and not stripped_line.endswith(":")
                and re.fullmatch(r"[\w+#/& -]+", heading)
                and not re.search(
                    r"\b(?:responsibilities|duties|about|benefits|perks|role|team|"
                    r"qualifications|salary|compensation|location|company|apply|"
                    r"overview|description|culture|tasks|stack|offer|who|what)\b",
                    heading, re.I,
                )
            )
            qualification = row and _QUALIFICATION_ROW.match(stripped_line)
            if not (_BULLET_PREFIX.match(line) or plain_list or unknown_label or qualification):
                section_kind = None
            for mention in row:
                kind = _classify_mention(line, mention, row, offset, section_kind)
                if kind:
                    observed_kinds[mention.name].add(kind)
        offset += len(raw_line)

    required = sorted(
        (skill for skill, kinds in observed_kinds.items() if "required" in kinds),
        key=str.casefold,
    )
    preferred = sorted(
        (
            skill
            for skill, kinds in observed_kinds.items()
            if "preferred" in kinds and "required" not in kinds
        ),
        key=str.casefold,
    )
    classified = set(required) | set(preferred)
    unclassified = sorted(
        (skill for skill in all_skills if skill not in classified),
        key=str.casefold,
    )
    return required, preferred, unclassified


def extract_experience_requirement(
    description: str,
    skill_mentions: list[SkillMention] | None = None,
) -> tuple[float | None, float | None]:
    """Extract an explicit overall experience range in years, if stated."""
    if _ZERO_EXPERIENCE.search(description):
        return 0.0, None

    mentions = (
        skill_mentions
        if skill_mentions is not None
        else find_skill_mentions(description)
    )
    offset = 0
    experience_section = False
    for raw_line in description.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        stripped_line = line.strip()
        if not stripped_line:
            offset += len(raw_line)
            continue
        if _EXPERIENCE_HEADING.match(stripped_line):
            experience_section = True
            offset += len(raw_line)
            continue
        is_bullet = bool(_BULLET_PREFIX.match(line))
        if not is_bullet:
            experience_section = False

        line_mentions = [
            mention
            for mention in mentions
            if offset <= mention.start < offset + len(line)
        ]
        for match in _EXPERIENCE_AMOUNT.finditer(line):
            context, clause_start = _experience_clause(
                line,
                match.start(),
                match.end(),
            )
            local_match_start = match.start() - clause_start
            left = context[:local_match_start]
            has_experience_context = bool(
                re.search(r"\bexperience\b", context, re.I)
                or _EXPERIENCE_MINIMUM_PREFIX.search(left)
            )
            if not experience_section and not has_experience_context:
                continue
            if _EXPERIENCE_FALSE_CONTEXT.search(context):
                continue
            if _is_technology_specific_experience(
                line,
                match,
                line_mentions,
                offset,
            ):
                continue

            unit = match.group("unit").casefold()
            divisor = 12.0 if unit.startswith("month") else 1.0
            minimum = float(match.group("first")) / divisor
            maximum_text = match.group("second")
            maximum = float(maximum_text) / divisor if maximum_text else None
            if maximum is not None and maximum < minimum:
                continue
            return minimum, maximum
        offset += len(raw_line)

    return None, None


def _is_technology_specific_experience(
    line: str,
    amount_match: re.Match[str],
    mentions: list[SkillMention],
    line_start: int,
) -> bool:
    """Avoid presenting a clearly skill-specific duration as overall experience."""
    for mention in mentions:
        local_start = mention.start - line_start
        local_end = mention.end - line_start
        if not (0 <= local_start <= local_end <= len(line)):
            continue
        if local_end <= amount_match.start():
            between_skill_and_amount = line[local_end:amount_match.start()]
            technology_experience_before = re.search(
                r"\bexperience\s*(?:with|in|using)?\s*[:,\u2014-]?\s*$",
                between_skill_and_amount,
                re.IGNORECASE,
            )
            if technology_experience_before:
                return True
        elif local_start >= amount_match.end():
            between_amount_and_skill = line[amount_match.end():local_start]
            after_skill = line[local_end:]
            technology_experience_after = re.search(
                r"\bexperience\s+(?:with|in|using)\s*$",
                between_amount_and_skill,
                re.IGNORECASE,
            )
            if technology_experience_after:
                return True
            if (
                re.fullmatch(r"\s*(?:of|in)\s*", between_amount_and_skill, re.I)
                and re.match(r"\s+experience\b", after_skill, re.I)
            ):
                return True
    return False


def _experience_clause(line: str, start: int, end: int) -> tuple[str, int]:
    """Limit experience context to the sentence or semicolon-delimited clause."""
    boundaries = list(re.finditer(r"[;!?]|(?<=\.)\s+", line))
    clause_start = 0
    clause_end = len(line)
    for boundary in boundaries:
        if boundary.end() <= start:
            clause_start = boundary.end()
        elif boundary.start() >= end:
            clause_end = boundary.start()
            break
    return line[clause_start:clause_end], clause_start


def analyze_job_description(
    job_description: str,
    job_title: str | None = None,
) -> JobAnalysisResult:
    """Analyze text without FastAPI and keep optional vectors in memory only."""
    # Keep deterministic extraction/classification usable without importing
    # heavy numerical/model dependencies. The embedding path is loaded only
    # when full job analysis actually needs it.
    from app.ai.embedding_service import (
        EmbeddingServiceError,
        EmbeddingSettings,
        generate_document_embedding,
        get_embedding_settings,
    )

    cleaned_description = clean_resume_text(job_description)
    skill_result = extract_skills(cleaned_description)
    mentions = find_skill_mentions(cleaned_description)
    required, preferred, unclassified = classify_skill_requirements(
        cleaned_description,
        skill_result["all_skills"],
        mentions,
    )
    experience_min, experience_max = extract_experience_requirement(
        cleaned_description,
        mentions,
    )

    embedding_result: DocumentEmbeddingResult | None = None
    try:
        embedding_settings = get_embedding_settings()
    except ValueError:
        embedding_settings = EmbeddingSettings(model_name=MODEL_NAME)
    else:
        try:
            embedding_result = generate_document_embedding(
                cleaned_description,
                settings=embedding_settings,
            )
        except (EmbeddingServiceError, ValueError):
            # Rule-based findings remain useful when the optional local model
            # is unavailable or configured limits cannot process this text.
            embedding_result = None

    return JobAnalysisResult(
        job_title=_resolve_job_title(cleaned_description, job_title),
        job_description=job_description,
        cleaned_job_description=cleaned_description,
        skills=skill_result["skills"],
        all_skills=skill_result["all_skills"],
        total_skills=skill_result["total_skills"],
        required_skills=required,
        preferred_skills=preferred,
        unclassified_skills=unclassified,
        experience_min=experience_min,
        experience_max=experience_max,
        embedding_model_name=embedding_settings.model_name,
        embedding_result=embedding_result,
    )


__all__ = [
    "JobAnalysisResult",
    "analyze_job_description",
    "classify_skill_requirements",
    "extract_experience_requirement",
]
