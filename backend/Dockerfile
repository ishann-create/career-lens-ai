# Download the pinned model in a disposable builder. Only verified artifacts
# are copied into the runtime image; Hugging Face Hub is not a runtime package.
FROM python:3.12-slim AS model-builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build
COPY requirements-model-build.txt ./
RUN python -m pip install --requirement requirements-model-build.txt
COPY prepare_onnx_model.py ./
RUN python prepare_onnx_model.py --output /models/all-MiniLM-L6-v2-onnx


FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    AI_PROVIDER=groq \
    EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2 \
    EMBEDDING_DEVICE=cpu \
    EMBEDDING_PROVIDER=onnxruntime \
    EMBEDDING_ONNX_MODEL_PATH=/app/models/all-MiniLM-L6-v2-onnx/onnx/model.onnx \
    EMBEDDING_ONNX_TOKENIZER_PATH=/app/models/all-MiniLM-L6-v2-onnx/tokenizer.json \
    EMBEDDING_CPU_THREADS=1 \
    EMBEDDING_MAX_CONCURRENT_REQUESTS=1 \
    EMBEDDING_BATCH_SIZE=8 \
    EMBEDDING_LOCAL_FILES_ONLY=true \
    DB_POOL_SIZE=2 \
    DB_MAX_OVERFLOW=1 \
    DB_POOL_TIMEOUT=10 \
    DB_POOL_RECYCLE=1800 \
    DB_CONNECT_TIMEOUT=10

RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app --create-home app

WORKDIR /app
COPY requirements-cloud.txt ./
RUN python -m pip install --requirement requirements-cloud.txt

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY --from=model-builder /models/all-MiniLM-L6-v2-onnx ./models/all-MiniLM-L6-v2-onnx

RUN chown -R app:app /app
USER app:app

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
