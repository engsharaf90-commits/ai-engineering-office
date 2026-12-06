FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 office

WORKDIR /app/backend
COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# Repository content the backend reads at runtime (agent specs, workflows, templates, seed knowledge).
COPY agents /app/agents
COPY workflows /app/workflows
COPY templates /app/templates
COPY knowledge-base /app/knowledge-base
COPY .claude /app/.claude
COPY backend /app/backend

RUN mkdir -p /app/storage && chown -R office:office /app
USER office
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli init && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
