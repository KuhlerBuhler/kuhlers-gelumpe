# The editor page and both emulators in one image, the same three `npm start` runs.
# Node 20 or newer, Python 3.10 or newer with Unicorn (docs/development.md).

# The ESX-1's SH-3 core, built ahead in a stage of its own with gcc, so the image carries the library and no
# compiler. native.py names it after the source and the platform and loads it next to sh3.c (tools/esx/emu).
FROM node:26-bookworm-slim AS esx-core
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY tools/esx/emu/native.py tools/esx/emu/sh3.c ./
RUN CC=gcc python3 -c "import native; native.prebuild('sh3.c', 'core')"

FROM node:26-bookworm-slim

# The page has to listen on every interface: a published port reaches the
# container's own address, never 127.0.0.1 inside it. The emulators take the
# same variable.
ENV GELUMPE_HOST=0.0.0.0

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . .
COPY --from=esx-core /src/core/ tools/esx/emu/

# The page is plain files, so no npm ci is needed. The emulator gets its own
# venv from the project's setup, the pinned Unicorn included.
# The runtime patches are built, not committed (tools/patch/ensure-runtime.mjs, AGENTS.md).
# They are built here, after the venv, so a container starts without writing into
# /app; data/patches belongs to node as well, because a rebuild after a source change
# writes its lock and the new file there.
RUN npm run setup:emu \
 && node tools/patch/ensure-runtime.mjs \
 && mkdir -p /home/node/.gelumpe /SD /SM \
 && chown -R node:node /home/node/.gelumpe /SD /SM tools/emu/.venv data/patches

# The cards sit in /SD and /SM, folders the host can open (docker-compose.yaml binds ./SD and ./SM there);
# the flash and the ESX-1's NAND stay under HOME.
ENV HOME=/home/node
ENV GELUMPE_SD_DIR=/SD
ENV GELUMPE_FLASH_DIR=/home/node/.gelumpe/flash
ENV GELUMPE_SM_DIR=/SM
ENV GELUMPE_NAND_DIR=/home/node/.gelumpe/nand
USER node

EXPOSE 8737 8740 8741

# Healthy means the page answers. The emulators are not part of it: they start only when a page powers a
# device on, and an editor nobody has opened yet is a container that works. No curl in this image, so
# Node does the request.
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:8737/').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]

CMD ["node", "tools/start.mjs"]
