from app.services.job_analyzer import classify_skill_requirements
from app.services.skill_extractor import extract_skills
from app.services.text_preprocessor import clean_resume_text
from app.services.job_search import listings, rank_jobs


def classify(text):
    text = clean_resume_text(text)
    return classify_skill_requirements(text, extract_skills(text)["all_skills"])


def test_pasted_sections():
    assert classify("### Required Skills\nPython\nFastAPI\nSQL, Git\n"
                    "**Preferred Skills**\nRedis\nAWS\nResponsibilities:\nDocker") == (
        ["FastAPI", "Git", "Python", "SQL"], ["AWS", "Redis"], ["Docker"]
    )


def test_preserve_offsets_and_bullets():
    assert classify("Visit https://example.com/careers\nRequired Skills\n"
                    "• Python\nSQL\nPreferred Skills\n- Docker") == (
        ["Python", "SQL"], ["Docker"], []
    )


def test_job_filter_and_ranking():
    url = "https://job-boards.greenhouse.io/gitlab/jobs/"
    def row(i, location, content):
        return dict(title="Developer", absolute_url=url+str(i),
                    location={"name": location}, content="&lt;p&gt;Build services using "+content+"&lt;/p&gt;")
    rows = [row(1, "India", "Python"), row(2, "India", "Python and SQL"),
            row(3, "London", "SQL"), row(4, "India", "NoSQL")]
    rows.append(dict(rows[0], absolute_url="javascript:alert(1)"))
    jobs = list(listings("gitlab", rows))
    assert len(jobs) == 4
    assert [j["url"] for j in rank_jobs(["Python", "SQL"], jobs, "india")] == [url+"2", url+"1"]


def test_backend_job_with_unrecognized_items():
    required, preferred, other = classify(
        "Required Skills\nPython\nFastAPI\nPostgreSQL\nSQL\nREST APIs\nSQLAlchemy\n"
        "Git\nDocker\nLinux\nObject-Oriented Programming\nData Structures and Algorithms\n"
        "Authentication and Authorization\nPytest\nPreferred Skills\nAWS\nRedis\nMongoDB\n"
        "Kubernetes\nCI/CD\nGitHub Actions\nMicroservices\nGraphQL\nMachine Learning\n"
        "Natural Language Processing\nElasticsearch\nRabbitMQ"
    )
    assert {"Python", "Git", "Docker", "Linux", "pytest"} <= set(required)
    assert {"Redis", "GraphQL", "Elasticsearch"} <= set(preferred)
    assert not other
