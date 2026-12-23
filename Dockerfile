FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir "uv==0.13.9" && uv sync --locked --no-dev
COPY common common
COPY services services
COPY variants variants
COPY observer observer
COPY scenarios scenarios
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["/app/.venv/bin/python", "-m", "uvicorn"]
