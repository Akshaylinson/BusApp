FROM python:3.13.11-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.11 /uv /usr/local/bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project && useradd --create-home transit
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY . .
RUN install -d -o transit -g transit /srv/.pytest_cache
USER transit
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
