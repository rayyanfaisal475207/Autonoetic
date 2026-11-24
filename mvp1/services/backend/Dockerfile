# Build context is mvp1/ (the uv workspace root), so shared packages are available:
#   docker build -f services/backend/Dockerfile .
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.24 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first, for layer caching.
COPY pyproject.toml uv.lock ./
COPY services/backend/pyproject.toml services/backend/README.md services/backend/
COPY packages/contracts-py/pyproject.toml packages/contracts-py/README.md packages/contracts-py/
# Every workspace member's metadata must be present for uv to resolve the workspace.
COPY tools/mock-providers/pyproject.toml tools/mock-providers/README.md tools/mock-providers/
RUN uv sync --frozen --no-dev --package autonoetic-backend --no-install-workspace

COPY packages/contracts-py/autonoetic_contracts packages/contracts-py/autonoetic_contracts
COPY services/backend/autonoetic services/backend/autonoetic
RUN uv sync --frozen --no-dev --package autonoetic-backend --no-editable

RUN useradd --create-home --uid 10001 app     && mkdir -p /data/objects && chown app:app /data/objects
USER app

EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "autonoetic.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
