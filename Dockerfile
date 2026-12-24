FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV UV_LINK_MODE=copy HOST=0.0.0.0 HF_HOME=/models

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-cache

COPY *.py second_look.npz LICENSE ./
COPY static static

EXPOSE 8000
CMD [".venv/bin/python", "app.py"]
