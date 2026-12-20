"""Rule-based extraction of explicitly named technical skills."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any


SKILL_DICTIONARY_PATH = Path(__file__).resolve().parent.parent / "data" / "skills.json"
SKILL_CATEGORIES = (
    "programming_languages",
    "frontend",
    "backend",
    "databases",
    "cloud",
    "devops",
    "ai_ml",
    "data_science",
    "tools",
    "mobile_development",
    "testing",
    "operating_systems",
)

_EMAIL_PATTERN = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_URL_PATTERN = re.compile(
    r"(?i)\b(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>()]+"
    r"|\b(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|edu|gov|co|uk|in|ai)"
    r"(?:/[^\s<>()]*)?"
)
_WORD_BOUNDARY_START = r"(?<![A-Za-z0-9_])"
_WORD_BOUNDARY_END = r"(?![A-Za-z0-9_])"


class SkillDictionaryError(ValueError):
    """Raised when the skill catalog is malformed or has conflicting aliases."""


@dataclass(frozen=True)
class SkillMention:
    """One recognized canonical skill occurrence and its text positions."""

    category: str
    name: str
    start: int
    end: int


def validate_skill_dictionary(dictionary: Any) -> None:
    """Check category, skill, and alias structure before it is used."""
    if not isinstance(dictionary, dict):
        raise SkillDictionaryError("The skill dictionary must be a JSON object.")

    expected_categories = set(SKILL_CATEGORIES)
    if set(dictionary) != expected_categories:
        raise SkillDictionaryError(
            "The skill dictionary must contain exactly the supported categories."
        )

    canonical_names: set[str] = set()
    seen_aliases: dict[str, str] = {}

    for category in SKILL_CATEGORIES:
        category_skills = dictionary[category]
        if not isinstance(category_skills, list):
            raise SkillDictionaryError(f"Category '{category}' must contain a list.")

        for skill in category_skills:
            if not isinstance(skill, dict):
                raise SkillDictionaryError("Each skill entry must be an object.")

            name = skill.get("name")
            aliases = skill.get("aliases")
            if not isinstance(name, str) or not name.strip():
                raise SkillDictionaryError("Each skill needs a non-empty canonical name.")
            if not isinstance(aliases, list) or any(
                not isinstance(alias, str) or not alias.strip() for alias in aliases
            ):
                raise SkillDictionaryError(
                    f"Aliases for '{name}' must be a list of non-empty strings."
                )

            canonical_key = name.strip().casefold()
            if canonical_key in canonical_names:
                raise SkillDictionaryError(
                    f"Canonical skill '{name}' is defined more than once."
                )
            canonical_names.add(canonical_key)

            context_terms = skill.get("context_terms", [])
            if not isinstance(skill.get("case_sensitive", False), bool):
                raise SkillDictionaryError(
                    f"The case_sensitive setting for '{name}' must be true or false."
                )
            if not isinstance(context_terms, list) or any(
                not isinstance(term, str) or not term.strip()
                for term in context_terms
            ):
                raise SkillDictionaryError(
                    f"Context terms for '{name}' must be non-empty strings."
                )
            if context_terms and not skill.get("case_sensitive", False):
                raise SkillDictionaryError(
                    f"Ambiguous skill '{name}' must use case-sensitive matching."
                )

            for alias in [name, *aliases]:
                alias_key = alias.strip().casefold()
                existing_name = seen_aliases.get(alias_key)
                if existing_name is not None and existing_name.casefold() != canonical_key:
                    raise SkillDictionaryError(
                        f"Alias '{alias}' conflicts between '{existing_name}' and '{name}'."
                    )
                seen_aliases[alias_key] = name


@lru_cache(maxsize=8)
def _load_dictionary_cached(dictionary_path: Path) -> dict[str, list[dict[str, Any]]]:
    """Read and validate one dictionary file, caching its parsed JSON."""
    try:
        with dictionary_path.open("r", encoding="utf-8") as dictionary_file:
            dictionary = json.load(dictionary_file)
    except (OSError, json.JSONDecodeError) as error:
        raise SkillDictionaryError("The skill dictionary could not be loaded.") from error

    validate_skill_dictionary(dictionary)
    return dictionary


def load_skill_dictionary(
    dictionary_path: Path | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Load the default catalog, or a supplied catalog path, with caching."""
    resolved_path = (dictionary_path or SKILL_DICTIONARY_PATH).resolve()
    return _load_dictionary_cached(resolved_path)


@lru_cache(maxsize=8)
def _compile_skill_patterns(dictionary_path: Path) -> tuple[tuple[Any, ...], ...]:
    """Compile all alias patterns once for a dictionary path."""
    dictionary = load_skill_dictionary(dictionary_path)
    compiled_patterns: list[tuple[Any, ...]] = []

    for category in SKILL_CATEGORIES:
        for skill in dictionary[category]:
            canonical_name = skill["name"]
            context_terms = skill.get("context_terms", [])
            context_pattern = None
            if context_terms:
                context_expression = "|".join(
                    re.escape(term)
                    for term in sorted(context_terms, key=len, reverse=True)
                )
                context_pattern = re.compile(
                    rf"(?<![A-Za-z0-9_])(?:{context_expression})(?![A-Za-z0-9_])",
                    re.IGNORECASE,
                )

            aliases = [canonical_name, *skill["aliases"]]
            for alias in aliases:
                case_sensitive = skill.get("case_sensitive", False) and (
                    alias.casefold() == canonical_name.casefold()
                )
                flags = 0 if case_sensitive else re.IGNORECASE
                escaped_alias = re.escape(alias.strip())
                boundary_end = _WORD_BOUNDARY_END
                if canonical_name == "C":
                    boundary_end = r"(?![A-Za-z0-9_+#])"
                pattern = re.compile(
                    rf"{_WORD_BOUNDARY_START}{escaped_alias}{boundary_end}",
                    flags,
                )
                compiled_patterns.append(
                    (
                        category,
                        canonical_name,
                        alias,
                        pattern,
                        context_pattern
                        if alias.casefold() == canonical_name.casefold()
                        else None,
                    )
                )

    # Longer aliases are checked first so names like React Native and
    # GitHub Actions take precedence over their shorter contained terms.
    compiled_patterns.sort(key=lambda item: len(item[2]), reverse=True)
    return tuple(compiled_patterns)


def _has_ambiguity_context(
    text: str,
    match: re.Match[str],
    context_pattern: re.Pattern[str] | None,
) -> bool:
    """Require a programming-related clue near ambiguous short skill names."""
    if context_pattern is None:
        return True

    line_start = (
        max(
            text.rfind("\n", 0, match.start()),
            text.rfind(".", 0, match.start()),
        )
        + 1
    )
    sentence_endings = [
        position
        for position in (text.find("\n", match.end()), text.find(".", match.end()))
        if position >= 0
    ]
    line_end = min(sentence_endings) if sentence_endings else len(text)
    if context_pattern.search(text[line_start:line_end]) is not None:
        return True

    # A lone R in a clearly labeled skills list is a common language entry.
    # Keep this narrow: ordinary prose and unlabeled single-letter mentions
    # still need an explicit programming/statistics context on their line.
    line = text[line_start:line_end]
    if match.group(0) != "R" or not re.fullmatch(
        r"\s*(?:[-*]|\d+[.)])\s+R\s*[,;:]?\s*",
        line,
    ):
        return False

    previous_lines = text[:line_start].splitlines()
    previous_heading = next(
        (previous.strip() for previous in reversed(previous_lines) if previous.strip()),
        "",
    )
    return bool(
        re.fullmatch(
            r"(?:(?:required|preferred|must[- ]have|bonus|optional|technical|"
            r"programming)\s+)*(?:skills?|programming\s+languages|languages)\s*:",
            previous_heading,
            re.IGNORECASE,
        )
    )


def find_skill_mentions(text: str) -> list[SkillMention]:
    """Return catalog-matched skill mentions with positions in the input text."""
    if not text or not text.strip():
        return []

    # Mask emails first so their domain portion is not mistaken for a URL.
    searchable_text = _EMAIL_PATTERN.sub(lambda m: " " * len(m.group()), text)
    searchable_text = _URL_PATTERN.sub(lambda m: " " * len(m.group()), searchable_text)
    dictionary_path = SKILL_DICTIONARY_PATH.resolve()

    candidates: list[tuple[int, int, str, str]] = []
    for category, canonical_name, _alias, pattern, context_pattern in (
        _compile_skill_patterns(dictionary_path)
    ):
        for match in pattern.finditer(searchable_text):
            if not _has_ambiguity_context(searchable_text, match, context_pattern):
                continue
            if canonical_name == "C" and re.match(
                r"\s+sharp\b",
                searchable_text[match.end():],
                re.IGNORECASE,
            ):
                continue
            candidates.append(
                (match.start(), match.end(), category, canonical_name)
            )

    # Process longer occurrences first. A short skill embedded in a longer
    # skill name is ignored, while a separate mention elsewhere is preserved.
    accepted_mentions: list[SkillMention] = []
    for start, end, category, canonical_name in sorted(
        candidates,
        key=lambda candidate: (candidate[1] - candidate[0], -candidate[0]),
        reverse=True,
    ):
        is_inside_longer_skill = any(
            start >= mention.start
            and end <= mention.end
            and canonical_name != mention.name
            for mention in accepted_mentions
        )
        if is_inside_longer_skill:
            continue
        accepted_mentions.append(
            SkillMention(category, canonical_name, start, end)
        )

    unique_mentions = {
        (mention.category, mention.name, mention.start, mention.end): mention
        for mention in accepted_mentions
    }
    return sorted(
        unique_mentions.values(),
        key=lambda mention: (mention.start, mention.end, mention.name.casefold()),
    )


def extract_skills(text: str) -> dict[str, Any]:
    """Find explicit catalog skills and return categorized canonical names.

    This function accepts cleaned resume text or job description text. It
    reports mentions only and does not infer proficiency or experience.
    """
    categorized_skills = {category: set() for category in SKILL_CATEGORIES}
    for mention in find_skill_mentions(text):
        categorized_skills[mention.category].add(mention.name)

    return _format_skill_results(categorized_skills)


def _format_skill_results(
    categorized_skills: dict[str, set[str]],
) -> dict[str, Any]:
    """Sort category contents and calculate unique totals consistently."""
    skills = {
        category: sorted(categorized_skills[category], key=str.casefold)
        for category in SKILL_CATEGORIES
    }
    all_skills = sorted(
        {skill for category_skills in skills.values() for skill in category_skills},
        key=str.casefold,
    )
    return {
        "skills": skills,
        "all_skills": all_skills,
        "total_skills": len(all_skills),
    }
