
# Python runtime
FROM python:3.13-slim

# Python and model-cache settings
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/model_cache \
    HF_HUB_CACHE=/app/model_cache/hub \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

# Copy package metadata and source code
COPY pyproject.toml README.md ./
COPY src/ ./src/


# Install CPU-only PyTorch
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 120 --retries 5 \
    --progress-bar raw \
    torch --index-url https://download.pytorch.org/whl/cpu

# Install application dependencies
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 120 --retries 5 \
    --progress-bar raw .

# Copy application configuration
COPY config.yaml ./config.yaml

# Run as a non-root user
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/model_cache \
    && chown -R app:app /app

USER app

EXPOSE 8000

# Start the API
CMD ["uvicorn", "rag_study_assistant.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
