from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_runtime_image_uses_cloud_requirements_and_single_non_root_worker():
    dockerfile = (BACKEND_ROOT / "Dockerfile").read_text(encoding="utf-8")
    runtime_requirements = (BACKEND_ROOT / "requirements-cloud.txt").read_text(
        encoding="utf-8"
    ).casefold()

    assert "from python:3.12-slim as model-builder" in dockerfile.casefold()
    assert "from python:3.12-slim as runtime" in dockerfile.casefold()
    assert "copy requirements-cloud.txt ./" in dockerfile.casefold()
    assert "user app:app" in dockerfile.casefold()
    assert "--host 0.0.0.0 --port ${port:-8000} --workers 1" in dockerfile.casefold()
    assert "sentence-transformers" not in runtime_requirements
    assert "transformers" not in runtime_requirements
    assert "torch==" not in runtime_requirements


def test_docker_context_excludes_credentials_and_local_artifacts():
    dockerignore = (BACKEND_ROOT / ".dockerignore").read_text(encoding="utf-8")

    for required_rule in (".env", ".env.*", ".venv/", "models_cache/", "*.log", "resumes/"):
        assert required_rule in dockerignore

    assert "!.env.production.example" in dockerignore
