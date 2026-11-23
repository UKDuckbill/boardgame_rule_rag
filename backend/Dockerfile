FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY backend ./backend
COPY data/recipes ./data/recipes
COPY data/ontology ./data/ontology

ENV PYTHONPATH=backend \
    FORWARDED_ALLOW_IPS=127.0.0.1
EXPOSE 8000

CMD ["sh", "-c", "if [ \"$FORWARDED_ALLOW_IPS\" = \"*\" ]; then echo 'FORWARDED_ALLOW_IPS=* is forbidden' >&2; exit 1; fi; exec uv run --no-dev uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips \"$FORWARDED_ALLOW_IPS\""]
