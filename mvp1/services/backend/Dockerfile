# Build context is mvp1/ (the uv workspace root), so shared packages are available:
#   docker build -f services/backend/Dockerfile .
#
# Two stages: uv and its download cache stay in the build stage, so the image that runs holds
# only the virtual environment (SRS SEC-14: the image scan covers what ships, MC2).
FROM python:3.12-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.11.24 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1

# Dependencies first, for layer caching.
COPY pyproject.toml uv.lock ./
COPY services/backend/pyproject.toml services/backend/README.md services/backend/
COPY packages/contracts-py/pyproject.toml packages/contracts-py/README.md packages/contracts-py/
# Every workspace member's metadata must be present for uv to resolve the workspace.
COPY tools/mock-providers/pyproject.toml tools/mock-providers/README.md tools/mock-providers/
RUN uv sync --frozen --no-dev --package autonoetic-backend --no-install-workspace

COPY packages/contracts-py/autonoetic_contracts packages/contracts-py/autonoetic_contracts
COPY services/backend/autonoetic services/backend/autonoetic
# All versioned configuration and the prompt files, read at runtime (MVP3 R1): every folder of
# config/, so a new one needs no change here. `python -m autonoetic.paths` checks them.
COPY config config
COPY prompts prompts
RUN uv sync --frozen --no-dev --package autonoetic-backend --no-editable

FROM python:3.12-slim

# Security fixes published since the base image was built (the image scan fails on fixed
# HIGH and CRITICAL findings).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 app && mkdir -p /data/objects && chown app:app /data/objects
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/config /app/config
COPY --from=build /app/prompts /app/prompts
# The loaders' default files live under this root (autonoetic/paths.py); each loader's own
# AUTONOETIC_* path setting still overrides its file.
ENV AUTONOETIC_CONFIG_DIR=/app/config
ENV AUTONOETIC_PROMPTS_DIR=/app/prompts
WORKDIR /app
USER app

EXPOSE 8000
# Our middleware writes the access log as JSON lines with the trace ID and the route
# template (MC6); uvicorn's own would repeat each request with its raw path.
CMD ["/app/.venv/bin/uvicorn", "autonoetic.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
