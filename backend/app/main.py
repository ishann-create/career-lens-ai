from fastapi import FastAPI

app = FastAPI(
    title="CareerLens AI",
    description="AI-powered Resume Analyzer and Job Matcher",
    version="0.1.0"
)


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