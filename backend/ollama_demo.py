import time

from ollama import Client

client = Client(
    host="http://localhost:11434",
    timeout=120.0
)

print("Requesting AI career recommendations...")

start_time = time.perf_counter()

response = client.chat(
    model="qwen2.5:1.5b",
    messages=[
        {
            "role": "system",
            "content": """
            You are a professional career advisor.

            Give practical and honest recommendations.
            Never invent candidate qualifications.
            Use only the supplied skill information.
            """
        },
        {
            "role": "user",
            "content": """
            Target job: Python Backend Developer

            Resume match score: 75%

            Matched skills:
            Python, FastAPI, Git

            Missing required skills:
            PostgreSQL, Docker

            Missing preferred skills:
            AWS

            Provide:
            1. A short career assessment.
            2. A suggested learning order.
            3. One practical project idea.
            4. Three interview questions.

            Keep the answer under 200 words.
            """
        }
    ],
    options={
        "temperature": 0.2,
        "num_predict": 350,
        "num_ctx": 2048
    }
)

end_time = time.perf_counter()

print("\n===== AI CAREER RECOMMENDATIONS =====\n")

print(response.message.content)

print("\n=====================================")

print(
    f"Generation time: {end_time - start_time:.2f} seconds"
)