FROM node:24-alpine AS build
RUN corepack enable
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
RUN pnpm install --frozen-lockfile --filter @storey/web...
COPY apps/web apps/web
ARG VITE_API_URL=http://localhost:8000
ARG VITE_OIDC_ISSUER=http://localhost:8080/realms/storey
ARG VITE_OIDC_CLIENT_ID=storey-web
RUN pnpm --filter @storey/web build

FROM nginx:1.29-alpine
COPY infra/docker/nginx-spa.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/apps/web/dist /usr/share/nginx/html
