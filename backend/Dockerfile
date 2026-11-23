FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY backend ./backend
COPY data/recipes ./data/recipes
COPY data/ontology ./data/ontology

ENV PYTHONPATH=backend
EXPOSE 8000

CMD ["uv", "run", "--no-dev", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
