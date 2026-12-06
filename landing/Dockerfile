# syntax=docker/dockerfile:1.7
# Landing page (dibsinbox.com): Astro builds static files, Caddy serves them on port 80.
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
# Optional overrides at build time (Coolify: mark them as build variables).
ARG SITE_URL=https://dibsinbox.com
ARG PUBLIC_APP_URL=https://app.dibsinbox.com
ENV SITE_URL=$SITE_URL PUBLIC_APP_URL=$PUBLIC_APP_URL
RUN npm run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 80
