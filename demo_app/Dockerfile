FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    "fastapi>=0.115,<1.0" \
    "httpx>=0.27,<1.0" \
    "prometheus-client>=0.20,<1.0" \
    "psycopg[binary]>=3.2,<4.0" \
    "psycopg-pool>=3.2,<4.0" \
    "pydantic>=2.7,<3.0" \
    "pyyaml>=6.0,<7.0" \
    "uvicorn>=0.30,<1.0"

COPY demo_app ./demo_app
COPY api ./api

ENV PYTHONPATH=/app
