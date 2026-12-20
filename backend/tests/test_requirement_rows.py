from app.services.job_analyzer import classify_skill_requirements
from app.services.skill_extractor import extract_skills
from app.services.text_preprocessor import clean_resume_text


def classify(text):
    text = clean_resume_text(text)
    return classify_skill_requirements(text, extract_skills(text)["all_skills"])


def test_qualification_sentences_without_bullets():
    assert classify("Required skills:\nExperience with Python and FastAPI\nProficiency in SQL"
                    "\nPreferred skills:\nWorking knowledge of Docker") == (
        ["FastAPI", "Python", "SQL"], ["Docker"], []
    )


def test_employer_headings_and_section_boundary():
    assert classify("What you’ll bring\nPython\nSQL\nNice-to-have skills\nDocker"
                    "\nResponsibilities:\nExperience with AWS") == (
        ["Python", "SQL"], ["Docker"], ["AWS"]
    )


def test_no_guessed_requirements():
    assert classify("Experience with Python\nOur team uses Docker") == (
        [], [], ["Docker", "Python"]
    )
