
# Python runtime
FROM python:3.13-slim

# Python and model-cache settings
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/model_cache \
    HF_HUB_CACHE=/app/model_cache/hub \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

# Keep the large GPU runtime cached across application and frontend edits.
ARG TORCH_VARIANT=cu130
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 120 --retries 5 \
    --progress-bar off \
    "torch==2.14.0+${TORCH_VARIANT}" --index-url "https://download.pytorch.org/whl/${TORCH_VARIANT}"

COPY pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -c "import tomllib; print(*tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies'], sep='\n')" \
    | pip install --timeout 120 --retries 5 --progress-bar off -r /dev/stdin

COPY README.md ./
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-deps . && pip check

# Copy application configuration
COPY config.yaml ./config.yaml

# Run as a non-root user
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/model_cache \
    && mkdir -m 0700 /app/data \
    && chown -R app:app /app

USER app

EXPOSE 8000

# Start the API
CMD ["uvicorn", "rag_study_assistant.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
