"""Deterministic tests for interview topic planning and validation."""

import json
from types import SimpleNamespace

import pytest

from app.ai.ollama_service import (
    OllamaService, OllamaServiceError, OllamaSettings,
    StructuredGeneration, StructuredGenerationDiagnostics,
)
from app.schemas.interview import GeneratedQuestionList, GeneratedQuestionText, normalized_question
from app.services.interview_service import (
    InterviewOutputValidationError,
    InterviewTopic,
    _question_matches_skill_topic,
    _validate_sample_answer,
    _validate_generated_questions,
    generate_interview_questions,
    plan_interview_topics,
)


def matched_result(**overrides):
    values = {
        "job_title": "Python Backend Developer", "candidate_skills": ["Python", "FastAPI", "Git"],
        "matched_required_skills": ["Python", "FastAPI"], "missing_required_skills": ["PostgreSQL", "Docker"],
        "matched_preferred_skills": ["Git"], "missing_preferred_skills": ["AWS"],
        "matched_unclassified_skills": [], "unclassified_skills": [],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def gap_result():
    return {"high_priority": [{"skill": "PostgreSQL"}, {"skill": "Docker"}],
            "medium_priority": [{"skill": "AWS"}], "review_priority": []}


class FakeOllama:
    settings = OllamaSettings()

    def __init__(self, *, duplicate=False, formatting_duplicate=False, wrong_count=False, failure=None):
        self.duplicate = duplicate
        self.formatting_duplicate = formatting_duplicate
        self.wrong_count = wrong_count
        self.failure = failure
        self.call = None
        self.generated_questions = []

    def generate_structured(self, **kwargs):
        self.call = kwargs
        if self.failure:
            raise self.failure
        payload = json.loads(kwargs["prompt"].split("DATA: ", 1)[1])
        questions = []
        for topic in payload["topics"]:
            skill = topic["skill"]
            category = topic["category"]
            difficulty = payload["difficulty"]
            if category == "practical" and skill:
                question = {
                    "beginner": f"What small feature could you build with {skill} for a backend application?",
                    "intermediate": f"What backend feature would you build with {skill}, and how would you test it?",
                    "advanced": f"How would you prototype a backend feature with {skill} and measure its performance?",
                }[difficulty]
                hint = f"Describe a useful first step for {skill}."
            elif category == "scenario_based" and skill:
                question = f"A service using {skill} fails intermittently. How would you investigate it?"
                hint = f"Describe a useful first step for {skill}."
            elif category == "skill_gap" and skill:
                question = {
                    "beginner": f"How would you begin learning {skill} by creating and querying a small example?",
                    "intermediate": f"How would you learn {skill} by testing a small backend data task?",
                    "advanced": f"How would you evaluate {skill}'s operational trade-offs while learning to use it?",
                }[difficulty]
                hint = f"Describe a useful first step for {skill}."
            elif skill:
                question = {
                    "beginner": f"What problem can {skill} solve in a backend application?",
                    "intermediate": f"How does {skill} support a backend service, and what concept guides its use?",
                    "advanced": f"Which {skill} design trade-off would you measure first in a high-scale backend service?",
                }[difficulty]
                hint = f"Describe a useful first step for {skill}."
            elif category == "behavioral":
                question = "How would you collaborate with a teammate on a shared task?"
                hint = "Explain how you would communicate and agree on progress."
            else:
                question = "What would you consider first in this role?"
                hint = "Connect the decision to a role-related outcome."
            questions.append(GeneratedQuestionText(
                topic_ref=topic["topic_ref"], question=question, hint=hint,
                sample_answer="A strong response gives a clear approach and explains how the result would be checked.",
            ))
        self.generated_questions = [question.question for question in questions]
        if self.duplicate and len(questions) > 1:
            questions[1] = questions[0].model_copy()
        elif self.formatting_duplicate and len(questions) > 1:
            questions[1] = questions[1].model_copy(
                update={"question": f"  {questions[0].question.casefold()}!!!  "}
            )
        if self.wrong_count:
            questions = questions[:-1]
        generated = GeneratedQuestionList(questions=questions)
        validated = kwargs["validator"](generated)
        diagnostics = StructuredGenerationDiagnostics(
            attempts=1, completion_reason="stop", json_parsing_status="passed",
            schema_validation_status="passed", question_validation_status="passed",
        )
        return StructuredGeneration(validated, 2.5, diagnostics)


@pytest.mark.parametrize("difficulty", ["beginner", "intermediate", "advanced"])
def test_success_uses_selected_difficulty_and_sequential_python_metadata(difficulty):
    ollama = FakeOllama()
    result = generate_interview_questions(matched_result(), difficulty, 3, True, ollama, gap_result())
    normalized_mock_questions = {normalized_question(question) for question in ollama.generated_questions}
    assert len(normalized_mock_questions) == 3, ollama.generated_questions
    assert result.available is True, ollama.generated_questions
    assert result.source == "ollama"
    assert result.difficulty == difficulty
    assert [question.id for question in result.questions] == [1, 2, 3]
    assert result.total_questions == result.requested_questions == 3
    assert result.generation_time_seconds == 2.5
    assert [question.category for question in result.questions] == ["technical", "skill_gap", "practical"]
    assert len({question.question.casefold() for question in result.questions}) == 3
    assert [question.skill for question in result.questions] == ["Python", "PostgreSQL", "Python"]
    assert result.questions[0].skill_status == "matched"
    assert result.questions[1].skill_status == "missing_required"
    assert ollama.call["temperature"] == 0.2
    schema = ollama.call["response_model"].model_json_schema()
    assert "sample_answer" in schema["$defs"]["GeneratedQuestionText"]["properties"]
    assert "sample_answer" not in schema["$defs"]["GeneratedQuestionText"]["required"]
    assert result.diagnostics.question_validation_status == "passed"


def test_groq_interview_provider_is_labeled_and_title_is_reduced_to_category():
    class GroqFake(FakeOllama):
        provider_source = "groq"

    generated = GroqFake()
    result = generate_interview_questions(matched_result(), service=generated, gaps=gap_result())
    assert result.available is True
    assert result.source == "groq"
    prompt_data = json.loads(generated.call["prompt"].split("DATA: ", 1)[1])
    assert prompt_data["role_category"] == "software_engineering"
    assert "Python Backend Developer" not in generated.call["prompt"]


def test_declining_groq_consent_uses_deterministic_questions(monkeypatch):
    from app.ai import generation_provider

    monkeypatch.setattr(generation_provider, "configured_provider", lambda: "groq")
    result = generate_interview_questions(
        matched_result(), question_count=2, gaps=gap_result(), external_ai_consent=False
    )
    assert result.available is False
    assert result.source == "rule_based_fallback"
    assert len(result.questions) == 2
    assert result.diagnostics.fallback_reason == "external_consent_required"


def test_groq_rate_limit_reports_a_safe_cooldown_reason():
    from app.ai.groq_service import GroqServiceError

    result = generate_interview_questions(
        matched_result(), question_count=1,
        service=FakeOllama(failure=GroqServiceError("safe", diagnostic_code="rate_limited")),
        gaps=gap_result(),
    )
    assert result.source == "rule_based_fallback"
    assert "rate limited" in (result.diagnostics.fallback_reason or "")


def test_groq_connection_failure_does_not_report_ollama_as_the_failed_provider():
    from app.ai.groq_service import GroqServiceError

    result = generate_interview_questions(
        matched_result(), question_count=1,
        service=FakeOllama(failure=GroqServiceError("safe", diagnostic_code="connection_failure")),
        gaps=gap_result(),
    )
    assert result.source == "rule_based_fallback"
    assert result.diagnostics.fallback_reason == (
        "Groq could not be reached. Deterministic interview questions are shown."
    )
    assert "Ollama" not in (result.diagnostics.fallback_reason or "")


def test_topic_plan_includes_matched_and_missing_required_when_possible():
    topics = plan_interview_topics(matched_result(), "intermediate", 3, gap_result())
    assert topics[0].skill == "Python" and topics[0].skill_status == "matched"
    assert topics[1].skill == "PostgreSQL" and topics[1].skill_status == "missing_required"


def test_topic_planner_deduplicates_identity_without_dropping_focus():
    match = matched_result(
        matched_required_skills=[], matched_preferred_skills=[],
        missing_required_skills=["PostgreSQL"], missing_preferred_skills=[],
    )
    topics = plan_interview_topics(match, "intermediate", 3)

    assert [(topic.category, topic.skill, topic.skill_status) for topic in topics] == [
        ("skill_gap", "PostgreSQL", "missing_required"),
        ("practical", "PostgreSQL", "missing_required"),
        ("scenario_based", "PostgreSQL", "missing_required"),
    ]
    assert topics[0].focus == "learning and practical approach"


@pytest.mark.parametrize(
    "skill,category,question",
    [
        ("PostgreSQL", "technical", "How would you query POSTGRES for recent orders?"),
        ("JavaScript", "technical", "How would you use js to validate a form?"),
        ("React", "practical", "How would you build a component with REACT.JS?"),
        ("Kubernetes", "technical", "How would you configure a K8s deployment?"),
        ("C++", "technical", "What does C++ provide for this systems task?"),
    ],
)
def test_skill_topic_alignment_accepts_catalog_aliases_case_and_punctuation(skill, category, question):
    assert _question_matches_skill_topic(skill, category, question)


def test_skill_topic_alignment_rejects_an_unrelated_question_with_a_dangling_skill_name():
    assert not _question_matches_skill_topic(
        "Python", "technical", "What is the capital of France? Python."
    )


@pytest.mark.parametrize("skill,question", [
    (
        "Python",
        "Write a Python script that connects to a PostgreSQL database, retrieves all records from a specific table, and prints each record.",
    ),
    ("Python", "Implement a Python function that removes duplicate values from a list."),
    ("Python", "Build a REST API using Python and FastAPI."),
    ("Python", "Demonstrate how to read a CSV file using Python."),
    ("Python", "How would you optimize a Python function that processes a large dataset?"),
    ("PostgreSQL", "How do you create a connection to a PostgreSQL database using psycopg2 in Python?"),
])
def test_practical_validation_accepts_concrete_implementation_tasks(skill, question):
    topic = InterviewTopic(1, "practical", skill, "missing_required", "hands-on implementation")
    generated = GeneratedQuestionList(questions=[GeneratedQuestionText(
        topic_ref=1, question=question, hint="Describe one useful check.", sample_answer=None,
    )])

    validated = _validate_generated_questions(generated, [topic], "intermediate", False, None)

    assert validated.questions[0].question == question
    assert validated.questions[0].category == "practical"
    assert validated.questions[0].skill == skill
    assert validated.questions[0].skill_status == "missing_required"


def test_practical_category_rejects_a_conceptual_question_without_a_task():
    topic = InterviewTopic(1, "practical", "Python", "matched", "hands-on implementation")
    generated = GeneratedQuestionList(questions=[GeneratedQuestionText(
        topic_ref=1, question="What is Python?", hint="Explain its purpose.", sample_answer=None,
    )])

    with pytest.raises(InterviewOutputValidationError, match="practical question was not hands-on"):
        _validate_generated_questions(generated, [topic], "intermediate", False, None)


@pytest.mark.parametrize("question", [
    "How do you create a connection to a PostgreSQL database using psycopg2 in Python?",
    "How does PostgreSQL indexing work?",
    "What is a transaction in PostgreSQL?",
    "How would you create a table in PostgreSQL?",
    "How would you begin learning PostgreSQL?",
    "How do you connect to a Postgres database?",
])
def test_skill_gap_accepts_relevant_technical_practical_and_learning_questions(question):
    assert _question_matches_skill_topic("PostgreSQL", "skill_gap", question)


@pytest.mark.parametrize("question", [
    "Explain React component lifecycle.",
    "What are Python decorators?",
    "How does Docker networking work?",
    "What is the capital of France? PostgreSQL.",
])
def test_skill_gap_rejects_unrelated_and_incidental_skill_mentions(question):
    assert not _question_matches_skill_topic("PostgreSQL", "skill_gap", question)


@pytest.mark.parametrize("skill_status", ["missing_required", "missing_preferred"])
def test_skill_gap_validation_preserves_missing_skill_status(skill_status):
    topic = InterviewTopic(1, "skill_gap", "PostgreSQL", skill_status, "database concepts")
    generated = GeneratedQuestionList(questions=[GeneratedQuestionText(
        topic_ref=1,
        question="What is a transaction in PostgreSQL?",
        hint="Consider how a group of operations is handled.",
        sample_answer="A transaction groups database operations so they can succeed or be rolled back together.",
    )])

    validated = _validate_generated_questions(generated, [topic], "intermediate", True, None)

    assert validated.questions[0].category == "skill_gap"
    assert validated.questions[0].skill == "PostgreSQL"
    assert validated.questions[0].skill_status == skill_status


def test_topic_reference_rejects_questions_returned_in_the_wrong_order():
    topics = [
        InterviewTopic(1, "technical", "Python", "matched", "Python language fundamentals"),
        InterviewTopic(2, "skill_gap", "PostgreSQL", "missing_required", "database concepts"),
    ]
    generated = GeneratedQuestionList(questions=[
        GeneratedQuestionText(
            topic_ref=2, question="How would you query Postgres for a report?",
            hint="Compare the query plan.", sample_answer=None,
        ),
        GeneratedQuestionText(
            topic_ref=1, question="How would you use Python to parse a request?",
            hint="Describe one implementation choice.", sample_answer=None,
        ),
    ])
    with pytest.raises(InterviewOutputValidationError, match="different topic position") as error:
        _validate_generated_questions(generated, topics, "intermediate", False, "Backend Developer")
    assert error.value.question_index == 1
    assert error.value.expected_skill == "Python"


def test_general_behavioral_question_does_not_require_a_technical_skill():
    topic = InterviewTopic(1, "behavioral", None, "general", "communication and collaboration")
    generated = GeneratedQuestionList(questions=[GeneratedQuestionText(
        topic_ref=1,
        question="How would you keep a teammate informed when a shared task is delayed?",
        hint="Share the risk early and agree on the next step.",
        sample_answer=None,
    )])
    validated = _validate_generated_questions([generated][0], [topic], "intermediate", False, None)
    assert validated.questions[0].category == "behavioral"


def test_answers_disabled_are_not_requested_and_return_null():
    ollama = FakeOllama()
    result = generate_interview_questions(matched_result(), question_count=2,
                                          include_answers=False, service=ollama, gaps=gap_result())
    assert all(question.sample_answer is None for question in result.questions)
    assert "Do not generate answers" in ollama.call["prompt"]
    assert "sample_answer" not in ollama.call["response_model"].model_json_schema()["$defs"]["GeneratedQuestionTextWithoutAnswer"]["properties"]


def test_duplicate_and_wrong_count_output_fall_back():
    duplicate = generate_interview_questions(matched_result(), question_count=3, service=FakeOllama(duplicate=True), gaps=gap_result())
    formatting_duplicate = generate_interview_questions(
        matched_result(), question_count=3,
        service=FakeOllama(formatting_duplicate=True), gaps=gap_result(),
    )
    wrong_count = generate_interview_questions(matched_result(), question_count=3, service=FakeOllama(wrong_count=True), gaps=gap_result())
    assert duplicate.available is False and duplicate.source == "rule_based_fallback"
    assert formatting_duplicate.available is False
    assert formatting_duplicate.diagnostics.fallback_reason == "Ollama returned duplicate questions."
    assert wrong_count.available is False and wrong_count.total_questions == 3


def test_offline_fallback_uses_topic_skills_and_classifications():
    result = generate_interview_questions(matched_result(), question_count=3,
                                          service=FakeOllama(failure=OllamaServiceError("request timed out")), gaps=gap_result())
    assert not result.available
    assert result.source == "rule_based_fallback"
    assert result.questions[0].skill_status == "matched"
    assert result.questions[1].skill_status == "missing_required"
    assert all(len(question.sample_answer.split()) <= 80 for question in result.questions)


@pytest.mark.parametrize("difficulty,count", [("expert", 3), ("beginner", 0), ("advanced", 6)])
def test_planner_rejects_invalid_difficulty_and_counts(difficulty, count):
    with pytest.raises(ValueError):
        plan_interview_topics(matched_result(), difficulty, count)


def test_no_matched_skills_and_no_required_gaps_uses_preferred_then_general():
    match = matched_result(matched_required_skills=[], matched_preferred_skills=[],
                           missing_required_skills=[], missing_preferred_skills=["AWS"],
                           unclassified_skills=[])
    topics = plan_interview_topics(match, "beginner", 3)
    assert any(topic.skill == "AWS" and topic.skill_status == "missing_preferred" for topic in topics)
    assert len(topics) == 3


def test_no_detected_candidate_skills_still_selects_real_required_gaps():
    match = matched_result(candidate_skills=[], matched_required_skills=[], matched_preferred_skills=[],
                          missing_required_skills=["PostgreSQL"], missing_preferred_skills=[])
    topics = plan_interview_topics(match, "beginner", 2, {
        "high_priority": [{"skill": "PostgreSQL"}], "medium_priority": [], "review_priority": [],
    })
    assert topics[0].skill == "PostgreSQL"
    assert topics[0].skill_status == "missing_required"


def test_no_classified_job_skills_uses_general_topics_and_null_behavioral_skill():
    match = matched_result(matched_required_skills=[], missing_required_skills=[],
                           matched_preferred_skills=[], missing_preferred_skills=[],
                           unclassified_skills=[], matched_unclassified_skills=[])
    topics = plan_interview_topics(match, "advanced", 5)
    assert len(topics) == 5
    assert all(topic.skill is None and topic.skill_status == "general" for topic in topics)
    assert any(topic.category == "behavioral" for topic in topics)
    fallback = generate_interview_questions(match, "advanced", 5,
                                            service=FakeOllama(failure=OllamaServiceError("request timed out")))
    assert len({" ".join(question.question.casefold().split()) for question in fallback.questions}) == 5


def test_one_skill_can_support_distinct_questions_for_requested_count():
    match = matched_result(matched_required_skills=["Python"], missing_required_skills=[],
                           matched_preferred_skills=[], missing_preferred_skills=[],
                           unclassified_skills=[], matched_unclassified_skills=[])
    topics = plan_interview_topics(match, "intermediate", 5)
    assert len(topics) == 5
    assert len({topic.category for topic in topics}) >= 3
    assert len({topic.skill for topic in topics if topic.skill}) == 1


def test_repeated_skill_fallback_topics_use_distinct_question_angles():
    match = matched_result(
        matched_required_skills=[], matched_preferred_skills=[],
        missing_required_skills=["PostgreSQL"], missing_preferred_skills=[],
    )
    result = generate_interview_questions(
        match, question_count=3,
        service=FakeOllama(failure=OllamaServiceError("synthetic failure")),
    )
    questions = [question.question for question in result.questions]
    assert result.source == "rule_based_fallback"
    assert [question.category for question in result.questions] == [
        "skill_gap", "practical", "scenario_based",
    ]
    assert len({" ".join(text.casefold().split()) for text in questions}) == 3
    assert "learning" in questions[0].casefold()
    assert "practical task" in questions[1].casefold()
    assert "investigate" in questions[2].casefold()


def test_resume_text_and_personal_information_are_not_in_prompt():
    match = matched_result()
    match.resume_text = "Jane Candidate jane@example.com 555-555-1234"
    ollama = FakeOllama()
    generate_interview_questions(match, question_count=1, service=ollama, gaps=gap_result())
    prompt = ollama.call["prompt"]
    assert "Jane Candidate" not in prompt
    assert "jane@example.com" not in prompt
    assert "555-555-1234" not in prompt
    assert "resume_text" not in prompt


def test_real_ollama_service_retries_semantically_invalid_output_once():
    class MockOllamaClient:
        def __init__(self):
            self.calls = []

        def chat(self, **kwargs):
            self.calls.append(kwargs)
            payload = json.loads(kwargs["messages"][1]["content"].split("DATA: ", 1)[1])
            generated = []
            for topic in payload["topics"]:
                skill = topic["skill"]
                question = (f"How would you apply {skill} in the role?" if skill
                            else "How would you collaborate with a teammate in this role?")
                generated.append({"topic_ref": topic["topic_ref"], "question": question,
                                  "hint": "Describe a practical first step.",
                                  "sample_answer": "A strong answer explains an approach and how to check the outcome."})
            if len(self.calls) == 1 and len(generated) > 1:
                generated[1]["question"] = generated[0]["question"]
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"questions": generated})), done_reason="stop"
            )

    mock_client = MockOllamaClient()
    service = OllamaService(settings=OllamaSettings(max_retries=1), client=mock_client)
    result = generate_interview_questions(matched_result(), question_count=2,
                                          service=service, gaps=gap_result())
    assert result.available is True
    assert len(mock_client.calls) == 2
    assert "one short sentence" in mock_client.calls[1]["messages"][1]["content"]


def test_topic_mismatch_retry_repairs_only_invalid_question_and_keeps_good_questions():
    class TopicRepairClient:
        def __init__(self):
            self.calls = []

        def chat(self, **kwargs):
            self.calls.append(kwargs)
            user_message = kwargs["messages"][1]["content"]
            payload = json.loads(user_message.split("DATA: ", 1)[1])
            topics = payload["topics"]
            if len(self.calls) == 1:
                questions = [
                    "How would you use Python to handle a backend request?",
                    "How would you use Docker to package a backend service?",
                    "What small Python feature would you build and test?",
                ]
            else:
                correction = payload["correction"]
                assert correction["question_number"] == 2
                assert correction["expected_skill"] == "PostgreSQL"
                assert len(correction["previous_questions"]) == 3
                questions = [
                    previous["question"] for previous in correction["previous_questions"]
                ]
                questions[1] = "How would you learn PostgreSQL by testing a small schema?"
            result_questions = []
            for topic, question in zip(topics, questions):
                result_questions.append({
                    "topic_ref": topic["topic_ref"],
                    "question": question,
                    "hint": f"Describe a practical step for {topic['skill']}.",
                    "sample_answer": "A strong response explains an approach and how to check the result.",
                })
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"questions": result_questions})),
                done_reason="stop",
            )

    client = TopicRepairClient()
    service = OllamaService(settings=OllamaSettings(max_retries=1), client=client)
    rejections = []
    result = generate_interview_questions(
        matched_result(), question_count=3, service=service, gaps=gap_result(),
        rejection_callback=rejections.append,
    )

    assert result.available is True and result.source == "ollama"
    assert len(client.calls) == 2
    assert "Revise only the rejected question number" in client.calls[1]["messages"][1]["content"]
    assert result.questions[0].question == "How would you use Python to handle a backend request?"
    assert result.questions[1].question == "How would you learn PostgreSQL by testing a small schema?"
    assert result.questions[2].question == "What small Python feature would you build and test?"
    assert rejections == [{
        "attempt": 1,
        "question_index": 2,
        "expected_skill": "PostgreSQL",
        "expected_category": "skill_gap",
        "actual_question": "How would you use Docker to package a backend service?",
        "validation_failure_reason": (
            "Question does not ask about the selected skill 'PostgreSQL' in its skill_gap context."
        ),
    }]
    assert "How would you use Docker to package a backend service?" not in result.model_dump_json()


def test_topic_mismatch_retry_exhaustion_keeps_demo_diagnostics_and_falls_back():
    class AlwaysWrongTopicClient:
        def chat(self, **kwargs):
            payload = json.loads(kwargs["messages"][1]["content"].split("DATA: ", 1)[1])
            questions = []
            for topic in payload["topics"]:
                skill = topic["skill"]
                wrong_skill = "Docker" if skill == "PostgreSQL" else skill
                questions.append({
                    "topic_ref": topic["topic_ref"],
                    "question": f"How would you use {wrong_skill} in a backend service?",
                    "hint": "Describe one useful implementation step.",
                    "sample_answer": "A strong response explains an approach and a way to test it.",
                })
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"questions": questions})),
                done_reason="stop",
            )

    service = OllamaService(
        settings=OllamaSettings(max_retries=1), client=AlwaysWrongTopicClient(),
    )
    rejections = []
    result = generate_interview_questions(
        matched_result(), question_count=3, service=service, gaps=gap_result(),
        rejection_callback=rejections.append,
    )
    assert result.available is False and result.source == "rule_based_fallback"
    assert [item["attempt"] for item in rejections] == [1, 2]
    assert all(item["question_index"] == 2 for item in rejections)
    assert all(item["expected_skill"] == "PostgreSQL" for item in rejections)
    assert all(item["actual_question"].find("Docker") >= 0 for item in rejections)
    assert "Docker" not in result.model_dump_json()


@pytest.mark.parametrize("first_mode", ["invalid_json", "truncated"])
def test_real_ollama_service_retries_invalid_json_and_truncation(first_mode):
    class MockOllamaClient:
        def __init__(self):
            self.calls = 0
            self.options = []

        def chat(self, **kwargs):
            self.calls += 1
            self.options.append(kwargs["options"])
            payload = json.loads(kwargs["messages"][1]["content"].split("DATA: ", 1)[1])
            questions = []
            for topic in payload["topics"]:
                skill = topic["skill"] or "the role"
                questions.append({
                    "topic_ref": topic["topic_ref"],
                    "question": f"How would you approach {skill} in the role?",
                    "hint": f"Explain one practical step for {skill}.",
                    "sample_answer": "A strong response explains an approach and how to verify the outcome.",
                })
            if self.calls == 1 and first_mode == "invalid_json":
                content, reason = "{not valid JSON", "stop"
            else:
                content = json.dumps({"questions": questions})
                reason = "length" if self.calls == 1 and first_mode == "truncated" else "stop"
            return SimpleNamespace(message=SimpleNamespace(content=content), done_reason=reason)

    client = MockOllamaClient()
    service = OllamaService(settings=OllamaSettings(max_retries=1), client=client)
    result = generate_interview_questions(matched_result(), question_count=2,
                                          service=service, gaps=gap_result())
    assert result.available is True
    assert client.calls == 2
    assert [options["num_predict"] for options in client.options] == [1024, 1024]
    assert result.diagnostics.generation_attempt_count == 2
    assert result.diagnostics.json_parsing_status == "passed"
    assert result.diagnostics.schema_validation_status == "passed"


def test_structured_generation_caps_retry_count_at_one():
    class AlwaysInvalidClient:
        calls = 0

        def chat(self, **kwargs):
            self.calls += 1
            return SimpleNamespace(message=SimpleNamespace(content="not JSON"), done_reason="stop")

    client = AlwaysInvalidClient()
    service = OllamaService(settings=OllamaSettings(max_retries=4), client=client)
    result = generate_interview_questions(matched_result(), question_count=1,
                                          service=service, gaps=gap_result())
    assert result.available is False
    assert client.calls == 2
    assert result.diagnostics.fallback_reason == "Ollama returned invalid JSON."
    assert result.diagnostics.json_parsing_status == "failed"
    assert result.diagnostics.exception_class == "JSONDecodeError"


def test_first_person_sample_answer_is_removed_without_rejecting_question():
    class FirstPersonAnswerClient:
        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"questions": [{
                    "topic_ref": 1,
                    "question": "How would you use Python in this role?",
                    "hint": "Describe one implementation choice.",
                    "sample_answer": "I built a service with Python and deployed it.",
                }]})),
                done_reason="stop",
            )

    service = OllamaService(settings=OllamaSettings(max_retries=0), client=FirstPersonAnswerClient())
    match = matched_result(missing_required_skills=[], missing_preferred_skills=[])
    result = generate_interview_questions(match, question_count=1, service=service)
    assert result.available is True
    assert result.questions[0].sample_answer is None
    assert result.diagnostics.sample_answer_validation_status == "partial"
    assert "Some sample answers were omitted" in result.warnings[0]


@pytest.mark.parametrize("answer", [
    "Lists are mutable collections, while tuples are immutable collections. Lists are useful when elements need modification.",
    "A Python list can change after creation, while a tuple represents a fixed collection.",
])
def test_valid_technical_sample_answers_are_preserved(answer):
    assert _validate_sample_answer(answer) == (answer, None)


@pytest.mark.parametrize("answer,reason", [
    (None, "missing"),
    ("   ", "empty"),
    (" ".join(["word"] * 61), "excessive_length"),
    ("I built and deployed a Python service at my previous job.", "unsupported_personal_claim"),
    ("I am an expert Python engineer.", "first_person_claim"),
])
def test_invalid_optional_sample_answers_are_classified_without_rejecting_question(answer, reason):
    assert _validate_sample_answer(answer) == (None, reason)


def test_valid_question_is_preserved_when_answer_is_unsupported_personal_claim():
    class UnsupportedAnswerClient:
        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"questions": [{
                    "topic_ref": 1,
                    "question": "How would you begin learning PostgreSQL for a backend data task?",
                    "hint": "Describe one small query to practice.",
                    "sample_answer": "I led a team that built a Python service for my previous employer.",
                }]})), done_reason="stop",
            )

    diagnostics = []
    result = generate_interview_questions(
        matched_result(), question_count=1,
        service=OllamaService(settings=OllamaSettings(max_retries=0), client=UnsupportedAnswerClient()),
        rejection_callback=diagnostics.append,
    )
    assert result.available is True and result.source == "ollama"
    assert result.questions[0].question == "How would you begin learning PostgreSQL for a backend data task?"
    assert result.questions[0].sample_answer is None
    assert diagnostics == [{"kind": "sample_answer", "question_index": 1,
                            "reason": "unsupported_personal_claim"}]


def test_sample_answer_diagnostics_distinguish_missing_from_empty():
    assert _validate_sample_answer(None)[1] == "missing"
    assert _validate_sample_answer("  \n ")[1] == "empty"


def test_missing_sample_answer_keeps_valid_questions_and_reports_partial_answers():
    class MissingAnswerClient:
        calls = 0

        def chat(self, **kwargs):
            self.calls += 1
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"questions": [{
                    "topic_ref": 1,
                    "question": "How would you use Python in this role?",
                    "hint": "Describe one implementation choice.",
                }]})),
                done_reason="stop", prompt_eval_count=120, eval_count=40,
            )

    client = MissingAnswerClient()
    service = OllamaService(settings=OllamaSettings(max_retries=1), client=client)
    match = matched_result(missing_required_skills=[], missing_preferred_skills=[])
    result = generate_interview_questions(match, question_count=1, service=service)
    assert result.available is True
    assert result.source == "ollama"
    assert client.calls == 1
    assert result.questions[0].sample_answer is None
    assert result.diagnostics.sample_answer_validation_status == "partial"
    assert result.warnings
    assert result.diagnostics.generation_attempt_count == 1
    assert result.diagnostics.completion_reason == "stop"
    assert result.diagnostics.input_token_count == 120
    assert result.diagnostics.output_token_count == 40
    assert result.diagnostics.json_parsing_status == "passed"
    assert result.diagnostics.schema_validation_status == "passed"
    assert result.diagnostics.question_validation_status == "passed"
    assert result.diagnostics.exception_class is None


def test_timeout_is_safely_classified_in_fallback_diagnostics():
    class TimedOutClient:
        def chat(self, **kwargs):
            raise TimeoutError("private transport details")

    service = OllamaService(settings=OllamaSettings(), client=TimedOutClient())
    result = generate_interview_questions(matched_result(), question_count=1, service=service)
    assert result.available is False
    assert result.diagnostics.fallback_reason == "Ollama generation exceeded the configured timeout."
    assert result.diagnostics.exception_class == "TimeoutError"
    assert "private transport details" not in str(result.diagnostics.model_dump())


def test_unexpected_internal_error_has_a_safe_distinct_diagnostic():
    result = generate_interview_questions(
        matched_result(), question_count=1,
        service=FakeOllama(failure=RuntimeError("private internal details")),
    )
    assert result.available is False
    assert result.diagnostics.fallback_reason == "An unexpected internal error interrupted generation."
    assert result.diagnostics.exception_class == "RuntimeError"
    assert "private internal details" not in str(result.diagnostics.model_dump())
