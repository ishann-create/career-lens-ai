"""Dependency-free examples of skill-gap priorities and learning order."""
from types import SimpleNamespace
from app.services.skill_gap_analyzer import analyze_skill_gaps

SCENARIOS = [
    ("Python backend / DevOps gaps", ["Python", "SQL", "Git"], ["Python", "Docker", "Kubernetes"], ["PostgreSQL"], []),
    ("Frontend to full stack", ["JavaScript", "React", "HTML", "CSS"], ["React", "Node.js", "PostgreSQL"], ["Docker"], ["Git"]),
    ("All required skills present", ["Python", "FastAPI", "Docker", "Git"], ["Python", "FastAPI", "Docker"], ["Git"], []),
]

def main():
    for title, candidate, required, preferred, unclear in SCENARIOS:
        match=SimpleNamespace(candidate_skills=candidate, required_skills=required, preferred_skills=preferred,
                              unclassified_skills=unclear, additional_candidate_skills=sorted(set(candidate)-set(required)-set(preferred)-set(unclear)))
        result=analyze_skill_gaps(match)
        print(f"\n{title}")
        print("Required coverage:", f"{result['summary']['matched_required_count']}/{result['summary']['total_required_skills']}")
        print("Preferred coverage:", f"{result['summary']['matched_preferred_count']}/{result['summary']['total_preferred_skills']}")
        print("High priority:", [gap['skill'] for gap in result['high_priority']])
        print("Medium priority:", [gap['skill'] for gap in result['medium_priority']])
        print("Strengths:", result['relevant_strengths'])
        print("Additional:", result['additional_skills'])
        print("Learning order:", result['suggested_learning_order'])
        print("Foundations:", sorted({foundation for gap in result['high_priority']+result['medium_priority'] for foundation in gap['foundations_not_detected']}))

if __name__ == "__main__": main()
