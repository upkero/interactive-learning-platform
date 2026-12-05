FROM node:22-bookworm-slim AS build
WORKDIR /app

RUN npm install --global pnpm@9.15.9
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY frontend/package.json frontend/
COPY primitives/package.json primitives/
RUN pnpm --filter grasp-frontend... install --frozen-lockfile

COPY .prettierrc ./
COPY frontend/ frontend/
COPY primitives/src/ primitives/src/
COPY backend/openapi.json backend/
# The shipped registry has no bundled primitives yet. Expose the existing
# framework fixture for this build so the real viewer can render the config.
COPY infra/e2e/registry.ts primitives/src/registry.ts
ENV NEXT_TELEMETRY_DISABLED=1 API_INTERNAL_URL=http://api:8000
RUN pnpm --dir frontend build

FROM node:22-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000 API_INTERNAL_URL=http://api:8000
COPY --from=build --chown=node:node /app/frontend/.next/standalone ./
COPY --from=build --chown=node:node /app/frontend/.next/static ./frontend/.next/static
USER node
CMD ["node", "frontend/server.js"]
