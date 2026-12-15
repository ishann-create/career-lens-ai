"""Small local demonstration of one resume against five synthetic roles."""
from app.services.matching_engine import analyze_resume_job_match
from app.services.resume_processor import ProcessedResume

RESUME = """Backend developer. Python, FastAPI, Django, PostgreSQL, SQL, Docker, Git, REST APIs, Linux, React. Built scalable services and tested APIs."""
JOBS = {
"Python Backend Developer": "Required skills: Python, FastAPI, PostgreSQL. Preferred skills: Docker, Git. Build backend APIs.",
"Full Stack Developer": "Required skills: Python, React, JavaScript. Preferred skills: Docker, PostgreSQL. Build full stack applications.",
"React Frontend Developer": "Required skills: React, JavaScript, CSS, HTML. Preferred skills: TypeScript. Build user interfaces.",
"Machine Learning Engineer": "Required skills: Python, machine learning, TensorFlow. Preferred skills: Docker, SQL. Deploy ML models.",
"Graphic Designer": "Required skills: Adobe Photoshop, Figma, Illustrator. Preferred skills: CSS. Design visual assets.",
}

def main():
    resume=ProcessedResume("synthetic_resume.docx",None,RESUME,RESUME)
    results=[]
    for title, description in JOBS.items():
        result=analyze_resume_job_match(resume, description, title)
        results.append(result)
        print(f"\n{title}: score={result.overall_score} status={result.score_status}")
        print(f"required={result.required_skill_coverage} preferred={result.preferred_skill_coverage} cosine={result.semantic_similarity}")
        print(f"matched={result.matched_required_skills + result.matched_preferred_skills}")
        print(f"missing={result.missing_required_skills + result.missing_preferred_skills}")
    print("\nComparable jobs ranked by score:")
    ranked=sorted((item for item in results if item.overall_score is not None), key=lambda item: item.overall_score, reverse=True)
    for item in ranked: print(f"{item.job_title}: {item.overall_score}")

if __name__ == "__main__": main()
