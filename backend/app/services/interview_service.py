"""Plan, generate, validate, and safely fall back for interview questions."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Literal

from app.ai.interview_prompts import INTERVIEW_SYSTEM_PROMPT, build_interview_prompt
from app.ai.groq_service import GroqServiceError
from app.ai.ollama_service import (
    StructuredGenerationDiagnostics,
)
from app.ai.privacy import role_category
from app.ai.generation_provider import (
    GuidanceGenerationService,
    create_guidance_service,
    selected_model,
)
from app.schemas.interview import (
    Difficulty,
    GeneratedQuestionList,
    GeneratedQuestionListWithoutAnswers,
    InterviewDiagnostics,
    InterviewQuestion,
    InterviewResponse,
    normalized_question,
)
from app.services.skill_extractor import find_skill_mentions


@dataclass(frozen=True)
class InterviewTopic:
    """Python-selected topic metadata that the LLM cannot change."""

    id: int
    category: Literal["technical", "practical", "skill_gap", "scenario_based", "behavioral"]
    skill: str | None
    skill_status: Literal["matched", "missing_required", "missing_preferred", "unclassified", "general"]
    focus: str


class InterviewOutputValidationError(ValueError):
    """A safe, categorized validation failure for generated question wording."""

    def __init__(
        self,
        diagnostic_code: str,
        message: str,
        *,
        question_index: int | None = None,
        expected_skill: str | None = None,
        expected_category: str | None = None,
        actual_question: str | None = None,
        previous_questions: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic_code = diagnostic_code
        self.question_index = question_index
        self.expected_skill = expected_skill
        self.expected_category = expected_category
        self.actual_question = actual_question
        self.previous_questions = previous_questions or []


@dataclass(frozen=True)
class ValidatedInterviewOutput:
    """Validated questions plus whether any generated sample answers were omitted."""

    questions: list[InterviewQuestion]
    sample_answers_complete: bool
    sample_answer_issues: list[dict[str, Any]]


_FALLBACK_MESSAGES = {
    "connection_failure": "Could not connect to the Ollama server.",
    "timeout": "Ollama generation exceeded the configured timeout.",
    "model_unavailable": "The configured Ollama model is unavailable.",
    "truncated": "Ollama stopped before completing the response.",
    "invalid_json": "Ollama returned invalid JSON.",
    "schema_mismatch": "Ollama JSON did not match the required response schema.",
    "empty_response": "Ollama returned an empty response.",
    "question_count_mismatch": "Ollama returned a different number of questions than requested.",
    "duplicate_questions": "Ollama returned duplicate questions.",
    "topic_mismatch": "A generated question did not match its selected topic.",
    "missing_sample_answer": "A requested sample answer was missing.",
    "question_validation_failed": "Generated questions did not pass validation.",
    "unexpected_internal_error": "An unexpected internal error interrupted generation.",
    "invalid_output": "Ollama output did not pass validation.",
    "ollama_error": "Ollama could not complete the request.",
}

_GROQ_FALLBACK_MESSAGES = {
    "configuration": "Groq is not configured. Deterministic interview questions are shown.",
    "connection_failure": "Groq could not be reached. Deterministic interview questions are shown.",
    "rate_limited": "Groq is rate limited. Deterministic interview questions are shown; try again after the provider cooldown.",
    "provider_error": "Groq could not complete the request. Deterministic interview questions are shown.",
    "invalid_response": "Groq returned an invalid response. Deterministic interview questions are shown.",
    "invalid_json": "Groq returned invalid JSON. Deterministic interview questions are shown.",
    "schema_mismatch": "Groq output did not match the required response schema. Deterministic interview questions are shown.",
    "empty_response": "Groq returned an empty response. Deterministic interview questions are shown.",
    "truncated": "Groq stopped before completing the response. Deterministic interview questions are shown.",
    "question_validation_failed": "Groq questions did not pass validation. Deterministic interview questions are shown.",
    "timeout": "Groq generation timed out. Deterministic interview questions are shown.",
}


def _diagnostics_from_error(error: Exception, elapsed: float) -> InterviewDiagnostics:
    """Expose safe error categories and stage flags without exception text."""
    generation = getattr(error, "diagnostics", None)
    code = (getattr(error, "diagnostic_code", None)
            or getattr(generation, "failure_code", None)
            or "unexpected_internal_error")
    if code == "unexpected_internal_error":
        if isinstance(error, InterviewOutputValidationError):
            code = error.diagnostic_code
        elif "timeout" in type(error).__name__.casefold():
            code = "timeout"

    json_status = getattr(generation, "json_parsing_status", "not_started")
    schema_status = getattr(generation, "schema_validation_status", "not_started")
    question_status = getattr(generation, "question_validation_status", "not_started")
    if code == "invalid_json":
        json_status = "failed"
    elif code == "schema_mismatch":
        json_status = "passed"
        schema_status = "failed"
    elif code in {"question_count_mismatch", "duplicate_questions", "topic_mismatch",
                  "missing_sample_answer", "question_validation_failed"}:
        json_status = "passed"
        schema_status = "passed"
        question_status = "failed"

    attempts = getattr(generation, "attempts", 0)
    completion_reason = getattr(generation, "completion_reason", None)
    server_available = True if completion_reason is not None or json_status == "passed" else None
    model_available = server_available
    if code == "connection_failure":
        server_available, model_available = False, None
    elif code == "model_unavailable":
        server_available, model_available = True, False
    elif code in {"timeout", "unexpected_internal_error", "ollama_error"}:
        server_available, model_available = None, None
    duration = getattr(generation, "duration_seconds", None)
    messages = _GROQ_FALLBACK_MESSAGES if isinstance(error, GroqServiceError) else _FALLBACK_MESSAGES
    return InterviewDiagnostics(
        server_available=server_available,
        model_available=model_available,
        generation_attempt_count=attempts,
        completion_reason=completion_reason,
        input_token_count=getattr(generation, "prompt_eval_count", None),
        output_token_count=getattr(generation, "eval_count", None),
        generation_duration_seconds=duration if duration is not None else round(elapsed, 2),
        json_parsing_status=json_status,
        schema_validation_status=schema_status,
        question_validation_status=question_status,
        fallback_reason=messages.get(code, _FALLBACK_MESSAGES["unexpected_internal_error"]),
        exception_class=(getattr(generation, "exception_class", None) or type(error).__name__),
    )


def _diagnostics_from_generation(
    generation: StructuredGenerationDiagnostics, duration: float,
) -> InterviewDiagnostics:
    """Convert Ollama's safe counters into API/demo diagnostics."""
    return InterviewDiagnostics(
        server_available=True,
        model_available=True,
        generation_attempt_count=generation.attempts,
        completion_reason=generation.completion_reason,
        input_token_count=generation.prompt_eval_count,
        output_token_count=generation.eval_count,
        generation_duration_seconds=duration,
        json_parsing_status=generation.json_parsing_status,
        schema_validation_status=generation.schema_validation_status,
        question_validation_status=generation.question_validation_status,
    )


def _unique(values: list[str]) -> list[str]:
    """Retain first-seen skill order while removing duplicate names."""
    return list(dict.fromkeys(value for value in values if value))


def _topic_identity(
    topic: tuple[str, str | None, str, str],
) -> tuple[str, str | None, str]:
    """Identify a planned topic without treating its wording guidance as a new topic."""
    category, skill, skill_status, _focus = topic
    return category, skill, skill_status


def plan_interview_topics(
    match: Any, difficulty: Difficulty, question_count: int,
    gaps: dict[str, Any] | None = None,
) -> list[InterviewTopic]:
    """Select balanced topics deterministically from authoritative match results."""
    if difficulty not in {"beginner", "intermediate", "advanced"}:
        raise ValueError("Difficulty must be beginner, intermediate, or advanced.")
    if not 1 <= question_count <= 5:
        raise ValueError("Question count must be between 1 and 5.")

    matched = _unique(match.matched_required_skills + match.matched_preferred_skills)
    missing_required = _unique(
        [item["skill"] for item in gaps.get("high_priority", [])]
        if gaps is not None else match.missing_required_skills
    )
    missing_preferred = _unique(
        [item["skill"] for item in gaps.get("medium_priority", [])]
        if gaps is not None else match.missing_preferred_skills
    )
    unclassified = _unique(
        match.matched_unclassified_skills + [item["skill"] for item in gaps.get("review_priority", [])]
        if gaps is not None else match.unclassified_skills
    )

    groups: dict[str, list[tuple[str | None, str, str]]] = {
        "technical": [(skill, "matched", "core concepts and implementation") for skill in matched],
        "skill_gap": [(skill, "missing_required", "a fair question about learning or approaching the requirement")
                      for skill in missing_required]
        + [(skill, "missing_preferred", "a fair question about exploring this preferred skill")
           for skill in missing_preferred]
        + [(skill, "unclassified", "clarifying the candidate's exposure without assuming a requirement")
           for skill in unclassified],
        "practical": [],
        "scenario_based": [],
        "behavioral": [(None, "general", focus) for focus in (
            "communication and collaboration",
            "receiving feedback and adapting",
            "resolving a disagreement constructively",
            "organizing work under a deadline",
            "learning from a difficult problem",
        )],
    }
    relevant = matched or missing_required or missing_preferred or unclassified
    for skill in _unique(matched + missing_required + missing_preferred + unclassified):
        if skill in matched:
            status = "matched"
        elif skill in missing_required:
            status = "missing_required"
        elif skill in missing_preferred:
            status = "missing_preferred"
        else:
            status = "unclassified"
        groups["practical"].append((skill, status, "a small hands-on task"))
        groups["scenario_based"].append((skill, status, "a realistic troubleshooting or design scenario"))

    # If the job description has no classifiable skills, use role-based topics.
    if not relevant:
        for category, focus in (
            ("technical", "core technical responsibilities in the target role"),
            ("practical", "a basic practical task for the target role"),
            ("scenario_based", "a realistic challenge in the target role"),
        ):
            groups[category].append((None, "general", focus))

    topic_pool: list[tuple[str, str | None, str, str]] = []
    if question_count >= 2 and matched:
        topic_pool.append(("technical", matched[0], "matched", "core concepts and implementation"))
    if missing_required:
        topic_pool.append(("skill_gap", missing_required[0], "missing_required", "learning and practical approach"))
    elif not topic_pool and matched:
        topic_pool.append(("technical", matched[0], "matched", "core concepts and implementation"))

    category_order = ("skill_gap", "technical", "practical", "scenario_based", "behavioral")
    positions = {category: 0 for category in category_order}
    while len(topic_pool) < question_count:
        added = False
        for category in category_order:
            values = groups[category]
            position = positions[category]
            if position < len(values):
                skill, status, focus = values[position]
                positions[category] += 1
                candidate = (category, skill, status, focus)
                candidate_identity = _topic_identity(candidate)
                if any(_topic_identity(existing) == candidate_identity for existing in topic_pool):
                    continue
                topic_pool.append(candidate)
                added = True
                if len(topic_pool) == question_count:
                    break
        if not added:
            # Reuse unique skills in new categories rather than inventing skills.
            for skill in _unique(matched + missing_required + missing_preferred + unclassified):
                status = ("matched" if skill in matched else "missing_required" if skill in missing_required
                          else "missing_preferred" if skill in missing_preferred else "unclassified")
                for category, focus in (("practical", "a different hands-on implementation angle"),
                                        ("scenario_based", "a distinct troubleshooting decision")):
                    candidate = (category, skill, status, focus)
                    candidate_identity = _topic_identity(candidate)
                    if not any(_topic_identity(existing) == candidate_identity for existing in topic_pool):
                        topic_pool.append(candidate)
                        added = True
                        if len(topic_pool) == question_count:
                            break
                if len(topic_pool) == question_count:
                    break
            if not added:
                topic_pool.append(("behavioral", None, "general", "a distinct role-relevant problem-solving situation"))

    return [InterviewTopic(index, category, skill, status, focus)
            for index, (category, skill, status, focus) in enumerate(topic_pool[:question_count], start=1)]


def _topic_payload(topics: list[InterviewTopic], difficulty: Difficulty, include_answers: bool) -> dict[str, Any]:
    return {
        "difficulty": difficulty,
        "include_answers": include_answers,
        "topics": [
            {
                "topic_ref": topic.id,
                "category": topic.category,
                "skill": topic.skill,
                "focus": topic.focus,
            }
            for topic in topics
        ],
    }


def _fallback_wording(topic: InterviewTopic, job_title: str | None, difficulty: Difficulty) -> tuple[str, str, str | None]:
    role = job_title or "the target role"
    skill = topic.skill
    if topic.category == "behavioral":
        behavioral_examples = {
            "communication and collaboration": "How would you keep communication clear while collaborating with teammates on a shared project?",
            "receiving feedback and adapting": "How would you respond to feedback that changes your approach to a project?",
            "resolving a disagreement constructively": "How would you handle a disagreement with a teammate while working toward a shared project goal?",
            "organizing work under a deadline": "How would you organize work when several role-related tasks compete for a deadline?",
            "learning from a difficult problem": "How would you reflect on a difficult technical problem and apply what you learned next time?",
        }
        question = behavioral_examples.get(topic.focus, "How would you approach a new challenge in the target role?")
        hint = "Explain your approach, how you would communicate, and what a useful outcome would be."
        answer = "A strong response explains a clear approach, respectful communication, and how the outcome would be reviewed."
    elif skill:
        if topic.category == "skill_gap":
            question = {
                "beginner": f"What is {skill}, and how could you begin learning to use it in a {role} project?",
                "intermediate": f"How would you approach learning and applying {skill} in a {role} project?",
                "advanced": f"How would you evaluate design and operational trade-offs when applying {skill} in a {role} system?",
            }[difficulty]
            hint = f"Outline a small first step and how you would check your understanding of {skill}."
            answer = f"A strong response identifies a focused learning goal for {skill}, a small practice task, and a way to review the result."
        elif topic.category == "practical":
            question = {
                "beginner": f"What simple feature could you build with {skill} for a {role} application?",
                "intermediate": f"What small practical task would demonstrate how {skill} can support a {role} application?",
                "advanced": f"How would you prototype a {role} feature with {skill}, and which scalability constraint would you test first?",
            }[difficulty]
            hint = f"Choose a narrow feature and explain what a successful result would look like for {skill}."
            answer = f"A useful example defines a small outcome, applies {skill}, and explains how the result would be checked."
        elif topic.category == "scenario_based":
            question = {
                "beginner": f"A {role} feature using {skill} does not work as expected. What basic checks would you try?",
                "intermediate": f"A {role} service using {skill} starts failing intermittently. How would you investigate it?",
                "advanced": f"A {role} service using {skill} has intermittent latency at scale. How would you isolate the bottleneck?",
            }[difficulty]
            hint = f"Start with symptoms, logs, a safe reproduction, and one hypothesis about {skill}."
            answer = f"A clear approach gathers symptoms, checks logs and recent changes, reproduces the issue safely, and tests one {skill}-related hypothesis at a time."
        elif difficulty == "beginner":
            question = f"What problem can {skill} solve in a {role} application, and why?"
            hint = f"Define {skill} simply, then give a basic role-related example."
            answer = f"A concise explanation defines {skill} in plain language and connects it to one relevant task in the role."
        elif difficulty == "intermediate":
            question = f"How does {skill} work in a {role} service, and which core concept guides its use?"
            hint = f"Explain one implementation choice and a practical trade-off involving {skill}."
            answer = f"A good answer outlines a workable {skill} implementation, explains one trade-off, and describes how it would be tested."
        else:
            question = f"Which {skill} design trade-off would you measure first in a high-scale {role} system?"
            hint = f"Discuss architecture, likely constraints, and a measurable signal for {skill}."
            answer = f"A structured answer explains the architecture, identifies a likely {skill} bottleneck, and names metrics and mitigations."
    else:
        if topic.category == "practical" and difficulty == "beginner":
            question = f"What simple task could help you understand a {role} project, and how would you check it?"
        elif topic.category == "practical" and difficulty == "advanced":
            question = f"How would you prototype a scalable feature for a {role} system and choose its first performance metric?"
        elif topic.category == "practical":
            question = f"What small practical task would you complete first in a {role} role, and how would you verify it?"
        elif topic.category == "scenario_based" and difficulty == "beginner":
            question = f"A basic task in a {role} project fails. What would you check first?"
        elif topic.category == "scenario_based" and difficulty == "advanced":
            question = f"A {role} system slows down as usage grows. How would you identify and address the main bottleneck?"
        elif topic.category == "scenario_based":
            question = f"A {role} project is blocked by an unclear technical issue. How would you investigate it?"
        elif difficulty == "beginner":
            question = f"What is one basic technical responsibility in a {role} position?"
        elif difficulty == "advanced":
            question = f"How would you make an architectural decision for a {role} system and evaluate its scalability?"
        else:
            question = f"What technical responsibility in a {role} position would you clarify first when starting a new project?"
        hint = "Connect the responsibility to one practical outcome and a way to verify it."
        answer = "A useful response identifies a role-relevant outcome, clarifies constraints, and proposes a simple way to verify progress."
    return question, hint, answer


def _fallback_alternative_question(topic: InterviewTopic, role: str, variant: int) -> str:
    """Choose a different deterministic angle if a fallback template collides."""
    skill = topic.skill
    if skill:
        options = {
            "technical": [
                f"Which core {skill} concept matters most in a {role} service, and why?",
                f"What problem does {skill} solve for a {role} application?",
                f"Which {skill} trade-off would you measure first in a {role} system?",
                f"When might {skill} be the wrong choice for a {role} workload?",
                f"What evidence would show that {skill} is working well in a {role} service?",
            ],
            "skill_gap": [
                f"What short practice exercise would help you learn {skill} for a {role} project?",
                f"How would you check your understanding of {skill} before using it in a {role} service?",
                f"Which small {skill} example would you study first for a {role} role?",
                f"How could you compare two learning resources about {skill} for a {role} task?",
                f"What would you build to practice {skill} before applying it in a {role} project?",
            ],
            "practical": [
                f"Sketch a small {skill} feature for a {role} application and name one test for it.",
                f"Build a minimal {skill} component for {role}; what result would show it works?",
                f"What would you prototype with {skill} first for a {role} service?",
                f"How would you test a small feature that uses {skill} in a {role} application?",
                f"Choose a narrow {skill} task for {role} and describe its expected output.",
            ],
            "scenario_based": [
                f"A {skill} operation in a {role} service times out. What evidence would you inspect first?",
                f"A {role} service returns stale data from {skill}. How would you isolate the cause?",
                f"A recent {skill} change breaks a {role} workflow. What would you check first?",
                f"A {skill} query slows down in a {role} service. How would you investigate it?",
                f"A {role} service using {skill} fails intermittently. How would you reproduce the issue safely?",
            ],
        }
        choices = options.get(topic.category, options["technical"])
        return choices[variant % len(choices)]
    general_options = [
        f"How would you decide which task to complete first in a {role} project?",
        f"What would you clarify before starting an unfamiliar {role} assignment?",
        f"How would you check whether a {role} task is ready to hand off?",
        f"How would you explain a project delay to teammates in a {role} team?",
        f"What would you do if a {role} project goal changed near a deadline?",
    ]
    return general_options[variant % len(general_options)]


def _fallback_response(
    topics: list[InterviewTopic], job_title: str | None, difficulty: Difficulty,
    include_answers: bool, model: str, warning: str,
    diagnostics: InterviewDiagnostics | None = None,
) -> InterviewResponse:
    """Build deterministic questions without claiming successful AI generation."""
    questions = []
    seen: set[str] = set()
    for topic in topics:
        question, hint, answer = _fallback_wording(topic, job_title, difficulty)
        normalized = normalized_question(question)
        if normalized in seen:
            role = job_title or "the target role"
            for variant in range(5):
                question = _fallback_alternative_question(topic, role, variant)
                normalized = normalized_question(question)
                if normalized not in seen:
                    break
        seen.add(normalized)
        questions.append(InterviewQuestion(
            id=topic.id, category=topic.category, skill=topic.skill, difficulty=difficulty,
            question=question, hint=hint, sample_answer=answer if include_answers else None,
            skill_status=topic.skill_status,
        ))
    return InterviewResponse(
        job_title=job_title, difficulty=difficulty, requested_questions=len(topics),
        total_questions=len(questions), available=False, source="rule_based_fallback", model=model,
        questions=questions,
        generation_time_seconds=(diagnostics.generation_duration_seconds if diagnostics else None),
        warnings=[warning], diagnostics=diagnostics or InterviewDiagnostics(fallback_reason=warning),
    )


_TOPIC_CONTEXT_CUES = {
    "technical": (
        "what", "how", "why", "when", "which", "explain", "describe", "compare",
        "use", "apply", "implement", "write", "debug", "design", "configure",
        "query", "handle", "build", "create", "work", "support",
    ),
    "skill_gap": (
        "what", "how", "why", "when", "which", "explain", "describe", "compare",
        "use", "apply", "implement", "write", "debug", "design", "configure",
        "query", "handle", "build", "create", "work", "support",
        "learn", "learning", "approach", "start", "practice", "understand",
        "explore", "evaluate", "study", "begin",
    ),
    "practical": (
        "how", "what", "write", "create", "build", "implement", "develop", "design",
        "demonstrate", "configure", "debug", "refactor", "optimize", "optimise",
        "integrate", "connect", "read", "parse", "remove", "retrieve", "print",
        "convert", "prototype", "task", "feature", "script", "function", "api",
        "assignment", "exercise", "project",
    ),
    "scenario_based": (
        "scenario", "fail", "failure", "error", "issue", "troubleshoot",
        "investigate", "debug", "latency", "slow", "timeout", "break",
    ),
}
_PRACTICAL_ACTION_CUES = tuple(
    cue for cue in _TOPIC_CONTEXT_CUES["practical"] if cue not in {"how", "what"}
)


def _skill_mentions_in_sentence(skill: str, sentence: str) -> bool:
    """Match a canonical skill or catalog alias as a complete mention."""
    expected_mentions = find_skill_mentions(skill)
    if expected_mentions:
        expected_name = max(expected_mentions, key=lambda mention: mention.end - mention.start).name.casefold()
        return any(mention.name.casefold() == expected_name for mention in find_skill_mentions(sentence))

    # Keep custom skills usable when they are not listed in skills.json.
    phrase_pattern = re.compile(
        rf"(?<![A-Za-z0-9_]){re.escape(skill.strip())}(?![A-Za-z0-9_])",
        re.IGNORECASE,
    )
    return phrase_pattern.search(sentence) is not None


def _question_matches_skill_topic(skill: str, category: str, question: str) -> bool:
    """Require a catalog-recognized skill mention in a relevant question clause."""
    cues = _TOPIC_CONTEXT_CUES.get(category, _TOPIC_CONTEXT_CUES["technical"])
    cue_pattern = re.compile(rf"\b(?:{'|'.join(re.escape(cue) for cue in cues)})\b", re.IGNORECASE)
    # Keep periods inside names such as React.js and Node.js from splitting a sentence.
    sentences = re.split(r"(?<=[?!])\s+|(?<=\.)\s+(?=[A-Z])", question)
    return any(
        _skill_mentions_in_sentence(skill, sentence) and cue_pattern.search(sentence)
        for sentence in sentences
    )


def _generated_question_snapshot(generated: Any) -> list[dict[str, Any]]:
    """Keep only generated fields needed to preserve good questions on retry."""
    snapshots = []
    for question in generated.questions:
        snapshots.append({
            "topic_ref": question.topic_ref,
            "question": question.question,
            "hint": question.hint,
            "sample_answer": getattr(question, "sample_answer", None),
        })
    return snapshots


def _validate_generated_questions(
    generated: Any, topics: list[InterviewTopic], difficulty: Difficulty,
    include_answers: bool, job_title: str | None,
) -> ValidatedInterviewOutput:
    """Attach authoritative Python metadata and reject incorrect or duplicated output."""
    if len(generated.questions) != len(topics):
        raise InterviewOutputValidationError("question_count_mismatch", "The model returned the wrong number of questions.")
    output: list[InterviewQuestion] = []
    seen: set[str] = set()
    sample_answer_issues: list[dict[str, Any]] = []
    previous_questions = _generated_question_snapshot(generated)
    for question_index, (topic, wording) in enumerate(zip(topics, generated.questions), start=1):
        if wording.topic_ref != topic.id:
            raise InterviewOutputValidationError(
                "topic_mismatch", "The generated question is assigned to a different topic position.",
                question_index=question_index, expected_skill=topic.skill,
                expected_category=topic.category, actual_question=wording.question,
                previous_questions=previous_questions,
            )
        normalized = normalized_question(wording.question)
        if normalized in seen:
            raise InterviewOutputValidationError(
                "duplicate_questions", "The model returned duplicate questions.",
                question_index=question_index, expected_skill=topic.skill,
                expected_category=topic.category, actual_question=wording.question,
                previous_questions=previous_questions,
            )
        seen.add(normalized)
        if topic.skill and not _question_matches_skill_topic(topic.skill, topic.category, wording.question):
            raise InterviewOutputValidationError(
                "topic_mismatch",
                f"Question does not ask about the selected skill '{topic.skill}' in its {topic.category} context.",
                question_index=question_index, expected_skill=topic.skill,
                expected_category=topic.category, actual_question=wording.question,
                previous_questions=previous_questions,
            )
        if topic.category == "practical":
            practical_text = f"{wording.question} {wording.hint}".casefold()
            if not any(
                re.search(rf"\b{re.escape(cue)}\b", practical_text)
                for cue in _PRACTICAL_ACTION_CUES
            ):
                raise InterviewOutputValidationError(
                    "topic_mismatch", "A practical question was not hands-on.",
                    question_index=question_index, expected_skill=topic.skill,
                    expected_category=topic.category, actual_question=wording.question,
                    previous_questions=previous_questions,
                )
        if topic.category == "scenario_based":
            scenario_text = f"{wording.question} {wording.hint}".casefold()
            if not any(cue in scenario_text for cue in ("scenario", "fails", "failure", "error", "issue", "troubleshoot", "investigate", "debug", "latency", "slow", "timeout", "break")):
                raise InterviewOutputValidationError(
                    "topic_mismatch", "A scenario question did not describe a scenario.",
                    question_index=question_index, expected_skill=topic.skill,
                    expected_category=topic.category, actual_question=wording.question,
                    previous_questions=previous_questions,
                )
        if topic.skill is None and topic.category != "behavioral":
            title_words = [word.casefold() for word in (job_title or "").split() if len(word) > 2]
            wording_text = (wording.question + " " + wording.hint).casefold()
            if not (any(word in wording_text for word in title_words)
                    or any(term in wording_text for term in ("role", "position", "job", "team"))):
                raise InterviewOutputValidationError(
                    "topic_mismatch", "A general question did not refer to the target role."
                )
        sample_answer, answer_issue = _validate_sample_answer(
            wording.sample_answer if include_answers else None
        )
        if include_answers and answer_issue is not None:
            sample_answer_issues.append({"question_index": question_index, "reason": answer_issue})
        output.append(InterviewQuestion(
            id=len(output) + 1, category=topic.category, skill=topic.skill, difficulty=difficulty,
            question=wording.question, hint=wording.hint,
            sample_answer=sample_answer,
            skill_status=topic.skill_status,
        ))
    return ValidatedInterviewOutput(output, not sample_answer_issues, sample_answer_issues)


_PERSONAL_EXPERIENCE_PATTERNS = (
    re.compile(r"\bI\s+(?:have\s+)?(?:worked|built|created|developed|deployed|managed|led|used|implemented|designed|supported)\b", re.IGNORECASE),
    re.compile(r"\b(?:my|our)\s+(?:experience|previous|past|current)\s+(?:job|role|work|project|employer|team)\b", re.IGNORECASE),
    re.compile(r"\b(?:at|for)\s+my\s+(?:previous|current|last)\s+(?:job|company|employer|team)\b", re.IGNORECASE),
)
_FIRST_PERSON_CLAIM_PATTERN = re.compile(
    r"\b(?:I|we)\s+(?:am|was|were|can|could|will|would|know|prefer|believe|" 
    r"enjoy|like|specialize|specialise|excel)\b|\b(?:my|our)\s+\w+",
    re.IGNORECASE,
)


def _validate_sample_answer(answer: str | None) -> tuple[str | None, str | None]:
    """Keep concise factual answers and explain why an optional answer was omitted."""
    if answer is None:
        return None, "missing"
    cleaned = answer.strip()
    if not cleaned:
        return None, "empty"
    if len(cleaned.split()) > 60:
        return None, "excessive_length"
    if any(pattern.search(cleaned) for pattern in _PERSONAL_EXPERIENCE_PATTERNS):
        return None, "unsupported_personal_claim"
    if _FIRST_PERSON_CLAIM_PATTERN.search(cleaned):
        return None, "first_person_claim"
    return cleaned, None


def _safe_sample_answer(answer: str | None) -> str | None:
    """Compatibility helper returning only an accepted sample answer."""
    return _validate_sample_answer(answer)[0]


def generate_interview_questions(
    match: Any,
    difficulty: Difficulty = "intermediate",
    question_count: int = 3,
    include_answers: bool = True,
    service: GuidanceGenerationService | None = None,
    gaps: dict[str, Any] | None = None,
    rejection_callback: Callable[[dict[str, Any]], None] | None = None,
    external_ai_consent: bool = False,
) -> InterviewResponse:
    """Generate validated questions from one authoritative resume-job match."""
    topics = plan_interview_topics(match, difficulty, question_count, gaps)
    started = time.perf_counter()
    try:
        ollama = service or create_guidance_service(external_ai_consent)
    except Exception as error:
        diagnostics = _diagnostics_from_error(error, time.perf_counter() - started)
        reason = diagnostics.fallback_reason or _FALLBACK_MESSAGES["unexpected_internal_error"]
        return _fallback_response(topics, match.job_title, difficulty, include_answers, selected_model(external_ai_consent),
                                  reason, diagnostics)
    if ollama is None:
        return _fallback_response(
            topics, match.job_title, difficulty, include_answers,
            selected_model(external_ai_consent),
            "External AI consent was not provided; deterministic questions are shown.",
            InterviewDiagnostics(fallback_reason="external_consent_required"),
        )
    payload = _topic_payload(topics, difficulty, include_answers)
    # Never send a user-entered title to an external provider.
    payload["role_category"] = role_category(match.job_title)
    prompt = build_interview_prompt(payload)
    concise_prompt = build_interview_prompt(payload, concise=True)

    def report_validation_error(attempt: int, error: ValueError) -> None:
        """Send raw rejected wording only to an explicitly opted-in local demo."""
        if rejection_callback is None or not isinstance(error, InterviewOutputValidationError):
            return
        rejection_callback({
            "attempt": attempt,
            "question_index": error.question_index,
            "expected_skill": error.expected_skill,
            "expected_category": error.expected_category,
            "actual_question": error.actual_question,
            "validation_failure_reason": str(error),
        })

    def build_corrective_retry(attempt: int, error: ValueError) -> str:
        """Ask the bounded retry to fix rejected positions and retain good ones."""
        if not isinstance(error, InterviewOutputValidationError):
            return concise_prompt
        correction = {
            "attempt": attempt,
            "question_number": error.question_index,
            "expected_skill": error.expected_skill,
            "expected_category": error.expected_category,
            "reason": str(error),
            "previous_questions": error.previous_questions,
        }
        return build_interview_prompt(payload, concise=True, correction=correction)

    # Use the configured completion allowance; the model stops early when done.
    output_budget = min(1024, ollama.settings.num_predict)
    try:
        result = ollama.generate_structured(
            system_prompt=INTERVIEW_SYSTEM_PROMPT,
            prompt=prompt,
            concise_prompt=concise_prompt,
            response_model=(GeneratedQuestionList if include_answers
                            else GeneratedQuestionListWithoutAnswers),
            temperature=ollama.settings.temperature,
            num_predict=output_budget,
            validator=lambda generated: _validate_generated_questions(
                generated, topics, difficulty, include_answers, match.job_title
            ),
            on_validation_error=report_validation_error,
            retry_prompt_builder=build_corrective_retry,
        )
        questions = result.result
        sample_answers_complete = True
        sample_answer_issues: list[dict[str, Any]] = []
        if isinstance(questions, ValidatedInterviewOutput):
            sample_answers_complete = questions.sample_answers_complete
            sample_answer_issues = questions.sample_answer_issues
            questions = questions.questions
        diagnostics = _diagnostics_from_generation(result.diagnostics, result.duration_seconds)
        warnings = []
        if include_answers and not sample_answers_complete:
            warnings.append(
                "Some sample answers were omitted because the model did not provide safe, concise wording."
            )
            if rejection_callback is not None:
                for issue in sample_answer_issues:
                    rejection_callback({
                        "kind": "sample_answer",
                        "question_index": issue["question_index"],
                        "reason": issue["reason"],
                    })
            diagnostics = diagnostics.model_copy(
                update={"sample_answer_validation_status": "partial"}
            )
        elif include_answers:
            diagnostics = diagnostics.model_copy(
                update={"sample_answer_validation_status": "passed"}
            )
        else:
            diagnostics = diagnostics.model_copy(
                update={"sample_answer_validation_status": "not_requested"}
            )
        return InterviewResponse(
            job_title=match.job_title, difficulty=difficulty, requested_questions=question_count,
            total_questions=len(questions), available=True,
            source=getattr(ollama, "provider_source", "ollama"), model=ollama.settings.model,
            questions=questions, generation_time_seconds=result.duration_seconds, warnings=warnings,
            diagnostics=diagnostics,
        )
    except Exception as error:
        diagnostics = _diagnostics_from_error(error, time.perf_counter() - started)
        reason = diagnostics.fallback_reason or _FALLBACK_MESSAGES["unexpected_internal_error"]
        return _fallback_response(
            topics, match.job_title, difficulty, include_answers, ollama.settings.model, reason, diagnostics,
        )
