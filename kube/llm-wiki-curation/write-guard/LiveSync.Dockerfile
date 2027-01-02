FROM docker.io/library/node@sha256:7711aab0bb9feb387d3485569ee37afd3be7f3570d4d861566dded8a5a75b574 AS deps
WORKDIR /deps
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund

FROM ghcr.io/vrtmrz/livesync-cli@sha256:485ebd05685a37084059cd4105e074fb5d9391fadc9f41ed99fe12bfb2e993cb
COPY --from=deps /deps/node_modules /opt/curation-guard/node_modules
COPY lock.cjs install.cjs authority.mjs bridge.mjs operations.mjs socket.mjs /opt/curation-guard/
RUN node /opt/curation-guard/install.cjs livesync
