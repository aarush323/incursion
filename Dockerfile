# Root Dockerfile for Render deploys (repo-root build context, same image as apps/api/Dockerfile).
FROM python:3.12-slim-bookworm AS deps
WORKDIR /srv/apps/api
RUN pip install --no-cache-dir uv==0.10.8
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

FROM python:3.12-slim-bookworm
ENV PATH="/srv/apps/api/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin libzbar0 \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 fieldmark \
    && install -d -m 700 -o fieldmark /srv/.local
WORKDIR /srv/apps/api
COPY --from=deps /srv/apps/api/.venv .venv
COPY docs/contracts/decision-*.schema.json /srv/docs/contracts/
COPY apps/api/app app
USER fieldmark
CMD ["sh", "-c", "python -m app.bootstrap && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8047} --no-access-log"]
