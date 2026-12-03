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
ARG API_INTERNAL_URL=http://api:8000
ARG NEXT_PUBLIC_API_ORIGIN=
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm --dir frontend build

FROM node:22-bookworm-slim AS runner
WORKDIR /app
ARG API_INTERNAL_URL=http://api:8000
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000 API_INTERNAL_URL=${API_INTERNAL_URL}
COPY --from=build --chown=node:node /app/frontend/.next/standalone ./
COPY --from=build --chown=node:node /app/frontend/.next/static ./frontend/.next/static
USER node
EXPOSE 3000
CMD ["node", "frontend/server.js"]
