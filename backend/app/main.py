from fastapi import FastAPI
from app.api.embeddings import router as embeddings_router
from app.api.resumes import router as resumes_router

app = FastAPI(
    title="CareerLens AI",
    description="AI-powered Resume Analyzer and Job Matcher",
    version="0.1.0"
)

app.include_router(resumes_router)
app.include_router(embeddings_router)


@app.get("/")
def home():
    return {
        "message": "Welcome to CareerLens AI",
        "version": "0.1.0"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }
