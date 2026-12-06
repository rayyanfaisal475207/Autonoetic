# Build context is mvp1/ (the npm workspace root), so the generated API client is available:
#   docker build -f apps/web/Dockerfile .
# AUTONOETIC_API_ORIGIN is where /api is proxied; Next.js fixes rewrites at build time.
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
COPY apps/web/package.json apps/web/
COPY packages/api-client/package.json packages/api-client/
RUN npm ci

FROM deps AS build
ARG AUTONOETIC_API_ORIGIN=http://api:8000
ENV AUTONOETIC_API_ORIGIN=${AUTONOETIC_API_ORIGIN} NEXT_TELEMETRY_DISABLED=1
COPY packages/api-client packages/api-client
COPY apps/web apps/web
RUN npm run build --workspace @autonoetic/web

FROM node:22-alpine AS run
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
# Security fixes published since the base image was built; the standalone server needs only
# node, so the package managers bundled in the base image are removed (SRS SEC-14, MC2).
RUN apk upgrade --no-cache     && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack               /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /opt/yarn-*               /usr/local/bin/yarn /usr/local/bin/yarnpkg
RUN addgroup -S app && adduser -S -u 10001 -G app app
COPY --from=build --chown=app:app /app/apps/web/.next/standalone ./
COPY --from=build --chown=app:app /app/apps/web/.next/static ./apps/web/.next/static
COPY --from=build --chown=app:app /app/apps/web/public ./apps/web/public
USER app
EXPOSE 3000
CMD ["node", "apps/web/server.js"]
