from unittest.mock import patch

from app.services import natural_requirements as natural
from app.services.job_analyzer import classify_skill_requirements
from app.services.skill_extractor import extract_skills


def classify(text):
    skills = extract_skills(text)["all_skills"]
    required, preferred, unresolved = classify_skill_requirements(text, skills)
    labels, _ = natural.infer_requirements(text, set(unresolved))
    return set(required) | {s for s in labels if labels[s] == "required"}, (
        set(preferred) | {s for s in labels if labels[s] == "preferred"}
    )


def test_heading_free_listing():
    assert classify("We are looking for a backend developer with Python and FastAPI. "
                    "Proficiency in SQL is expected. AWS would be helpful.") == (
        {"Python", "FastAPI", "SQL"}, {"AWS"}
    )


def test_stack_negation_and_alternatives():
    assert classify("Our team uses Docker. No experience with Redis needed. "
                    "You must know Python or Java.") == (set(), set())


def test_no_consent_no_network():
    with patch.object(natural, "_ask", side_effect=AssertionError):
        assert natural.infer_requirements("You build services in Python.", {"Python"}) == ({}, [])


def test_ai_limited_to_unresolved_skills():
    answer = natural.Decisions(decisions=[natural.Decision(index=0, label="required")])
    with patch.object(natural, "_ask", return_value=answer) as ask:
        labels, notes = natural.infer_requirements(
            "Java is preferred. You build services in Python. No Docker needed.",
            {"Python", "Docker"}, True,
        )
        assert labels == {"Python": "required"} and notes
        assert ask.call_args.args[0] == [
            {"index": 0, "skill": "Python", "excerpt": "You build services in Python."}
        ]


def test_invalid_or_unavailable_ai_keeps_local_findings():
    for result in [None, natural.Decisions(decisions=[natural.Decision(index=4, label="required")])]:
        with patch.object(natural, "_ask", return_value=result):
            labels, notes = natural.infer_requirements(
                "You must know Python. Our team uses Docker.", {"Docker", "Python"}, True
            )
            assert labels == {"Python": "required"} and "unavailable" in notes[-1]


def test_duties_in_prose():
    assert classify("You’ll build APIs using Python and FastAPI. "
                    "Knowledge of Redis would be helpful.") == ({"Python", "FastAPI"}, {"Redis"})
