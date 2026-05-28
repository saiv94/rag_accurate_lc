# syntax=docker/dockerfile:1

# ---------- stage 1: build the React frontend ----------
FROM node:22-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---------- stage 2: python runtime (backend + static frontend) ----------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# libgomp1 is required by onnxruntime (a chromadb dependency).
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies from the lockfile (no app package — see [tool.uv] package=false).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Application code.
COPY config.py extractor.py ./
COPY backend/ ./backend/
COPY rag/ ./rag/

# Built frontend, served by FastAPI at the same origin as /api.
COPY --from=frontend /app/frontend/dist ./frontend/dist

# Ingested data (Chroma + extracted docs) lives here — mount a volume to persist it.
VOLUME ["/app/data"]
EXPOSE 8000

# OPENAI_API_KEY is NOT baked in — pass it at runtime: docker run -e OPENAI_API_KEY=...
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
