FROM ghcr.io/vrtmrz/livesync-cli@sha256:485ebd05685a37084059cd4105e074fb5d9391fadc9f41ed99fe12bfb2e993cb
COPY lock.cjs install.cjs /opt/curation-guard/
RUN node /opt/curation-guard/install.cjs livesync
