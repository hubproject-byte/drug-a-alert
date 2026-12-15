# UI image: build the React app, then serve the static files with nginx.
# Multi-stage: Node and node_modules exist only in the build stage; the final
# image is nginx + ~250 KB of static files.

# ---- build ----
FROM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# ---- serve ----
FROM nginx:1.27-alpine

# Links the published image to the GitHub repository (required for ghcr.io
# packages pushed by the CI workflow's token to be writable by this repo).
LABEL org.opencontainers.image.source="https://github.com/hubproject-byte/drug-a-alert" \
      org.opencontainers.image.description="Drug A alert: worklist UI" \
      org.opencontainers.image.licenses="UNLICENSED"
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=3s --retries=3 CMD wget -q -O /dev/null http://localhost/ || exit 1
