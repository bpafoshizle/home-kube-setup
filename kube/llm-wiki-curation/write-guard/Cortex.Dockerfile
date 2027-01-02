FROM docker.io/library/node@sha256:7711aab0bb9feb387d3485569ee37afd3be7f3570d4d861566dded8a5a75b574 AS deps
WORKDIR /deps
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund

FROM ghcr.io/aliasunder/vault-cortex@sha256:34fe02ddaead208ea276ebace53b10d47d9d493f717272f73845e42a30c3012b
USER root
COPY --from=deps /deps/node_modules /opt/curation-guard/node_modules
COPY lock.cjs endpoint.mjs authority.mjs install.cjs operations.mjs socket.mjs /opt/curation-guard/
RUN node /opt/curation-guard/install.cjs cortex
USER node
