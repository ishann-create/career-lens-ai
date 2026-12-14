from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

# Load the Hugging Face model
print("Loading AI model...")

model = SentenceTransformer(
    "sentence-transformers/all-MiniLM-L6-v2",
    device="cpu"
)

# Sample resume
resume = """
I am a Python backend developer with experience
in FastAPI, PostgreSQL, REST APIs and Docker.
"""

# Different job descriptions
jobs = {
    "Python Backend Developer": """
        Looking for a Python developer experienced
        in FastAPI, PostgreSQL, Docker and REST APIs.
    """,

    "Full Stack Developer": """
        Looking for a developer with experience
        in React, JavaScript, Python and SQL.
    """,

    "Machine Learning Engineer": """
        Looking for an engineer experienced in
        Python, TensorFlow, PyTorch and machine learning.
    """,

    "Graphic Designer": """
        Looking for a creative designer experienced
        in Photoshop, Illustrator and graphic design.
    """,

    "Digital Marketing Specialist": """
        Looking for a marketing professional experienced
        in SEO, social media and advertising campaigns.
    """
}

# Convert resume into an embedding
resume_embedding = model.encode(
    [resume],
    normalize_embeddings=True
)

# Convert all job descriptions into embeddings
job_embeddings = model.encode(
    list(jobs.values()),
    normalize_embeddings=True
)

# Calculate cosine similarity
similarities = cosine_similarity(
    resume_embedding,
    job_embeddings
)[0]

# Combine job titles with scores
results = list(zip(jobs.keys(), similarities))

# Sort from highest to lowest similarity
results.sort(
    key=lambda item: item[1],
    reverse=True
)

# Display results
print("\n===== RESUME MATCHING RESULTS =====\n")

for rank, (job_title, score) in enumerate(results, 1):
    print(f"{rank}. {job_title}")
    print(f"   Semantic Similarity: {score:.4f}\n")

print("Most Similar Job:", results[0][0])