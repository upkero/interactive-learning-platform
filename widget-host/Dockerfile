FROM node:22-alpine AS build
WORKDIR /app
RUN corepack enable && corepack prepare pnpm@9.15.9 --activate
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY primitives/package.json primitives/package.json
COPY frontend/package.json frontend/package.json
COPY sandbox/package.json sandbox/package.json
COPY widget-host/package.json widget-host/package.json
RUN pnpm install --frozen-lockfile
COPY primitives primitives
COPY widget-host widget-host
ARG VITE_LEGACY_WIDGET_PREVIEW=false
RUN pnpm --filter @grasp/widget-host build

FROM nginx:1.27-alpine
RUN apk add --no-cache nodejs
COPY --from=build /app/widget-host/dist/ /usr/share/nginx/html/
COPY --from=build /app/widget-host/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY widget-host/src/origin.mjs /usr/local/lib/grasp/src/
COPY widget-host/scripts/configure-widget-host.mjs /usr/local/lib/grasp/scripts/
COPY widget-host/nginx/10-configure-widget-host.sh /docker-entrypoint.d/10-configure-widget-host.sh
