# syntax=docker/dockerfile:1
# Build with BuildKit, no Docker daemon needed: `docker buildx build sandbox/` or `buildctl build --frontend dockerfile.v0
# --local context=sandbox --local dockerfile=sandbox` (docs/SANDBOX_DEPLOYMENT.md).
# The sandbox proxy (sandbox/server.mjs) with its workerd (Tier A) and Deno + Pyodide (Tier B) workers as its own container;
# docker-compose.yml builds it as `sandbox`.
# Debian, not alpine: the workerd binary needs glibc.
FROM denoland/deno:bin-2.5.6 AS deno
FROM node:22-bookworm-slim
# Deno at the version sandbox/py/versions.json pins (the proxy exits on a mismatch).
COPY --from=deno /deno /usr/local/bin/deno
# workerd refuses to start without the system CA certificates, which the slim image leaves out; bzip2 unpacks Pyodide.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates bzip2 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build
# Vendor the pinned Pyodide and its wheels at build time, so a run never downloads anything.
RUN cd py && deno task fetch-pyodide
# Inside a container the service must listen beyond loopback; outside one the default stays 127.0.0.1.
ENV ARP_SANDBOX_HOST=0.0.0.0
USER node
EXPOSE 8790
CMD ["node", "server.mjs"]
