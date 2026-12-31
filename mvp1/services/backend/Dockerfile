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
# Versioned policy configuration read at runtime (identity policy v1, MVP2 1; authority map
# v1, MVP2 2; scheduled jobs v1, MVP3 M3-01; need detection v1, MVP3 M3-10).
COPY config/identity config/identity
COPY config/authority config/authority
COPY config/scheduling config/scheduling
COPY config/proactive config/proactive
# The model registry and the versioned prompt files (MVP3 R1: REQ-4.22-02, REQ-4.22-14).
COPY config/models config/models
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
ENV AUTONOETIC_IDENTITY_POLICY=/app/config/identity/policy-v1.yaml
ENV AUTONOETIC_AUTHORITY_MAP=/app/config/authority/map-v1.yaml
ENV AUTONOETIC_SCHEDULING_CONFIG=/app/config/scheduling/schedules-v1.yaml
ENV AUTONOETIC_NEEDS_CONFIG=/app/config/proactive/needs-v1.yaml
ENV AUTONOETIC_MODEL_REGISTRY=/app/config/models/registry.yaml
ENV AUTONOETIC_PROMPTS_DIR=/app/prompts
WORKDIR /app
USER app

EXPOSE 8000
# Our middleware writes the access log as JSON lines with the trace ID and the route
# template (MC6); uvicorn's own would repeat each request with its raw path.
CMD ["/app/.venv/bin/uvicorn", "autonoetic.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
