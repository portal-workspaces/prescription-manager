FROM python:3.12-slim AS base

WORKDIR /app

# System deps for async SQLite and general build
RUN apt-get update && \
    apt-get install -y --no-install-recommends gcc && \
    rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN pip install --no-cache-dir .

FROM python:3.12-slim

WORKDIR /app

COPY --from=base /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=base /usr/local/bin/uvicorn /usr/local/bin/uvicorn

COPY src/ ./src/

ENV PYTHONPATH=/app/src
EXPOSE 8000

ENTRYPOINT ["uvicorn", "prescription_manager.main:app", "--host", "0.0.0.0", "--port", "8000"]
