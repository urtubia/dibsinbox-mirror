# syntax=docker/dockerfile:1.7
FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci

# ---- dev: Vite dev server; source is bind-mounted by compose ----
FROM deps AS dev
COPY . .
EXPOSE 5173
# node_modules lives in a volume: install on start so new dependencies show up after a restart.
CMD ["sh", "-c", "npm install --no-audit --no-fund && exec npm run dev -- --host 0.0.0.0"]

# ---- build: static assets (served by Caddy in production) ----
FROM deps AS build
COPY . .
RUN npm run build

# ---- prod: Caddy serves the built app and proxies the API (see Caddyfile) ----
FROM caddy:2-alpine AS prod
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 80 443
