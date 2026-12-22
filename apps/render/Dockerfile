# Render de Shorts (Remotion + FFmpeg) para el VPS. Sin GPU: Chrome headless en CPU.
FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg ca-certificates fonts-noto-color-emoji \
      libnss3 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 libgbm1 libasound2 libxrandr2 libxkbcommon0 \
      libxfixes3 libxcomposite1 libxdamage1 libpango-1.0-0 libcairo2 libcups2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts && npx remotion browser ensure
COPY server.mjs tsconfig.json ./
COPY scripts ./scripts
COPY src ./src
COPY public/brand ./public/brand
# Retratos y fondo viven en el volumen (no van al repo): /data/media -> public/media.
# Usuario sin privilegios; el runner deja las carpetas de cada story con permiso de escritura.
RUN ln -s /data/media public/media && mkdir -p public/tts public/sfx && chown -R node:node /app
USER node
EXPOSE 3000
CMD ["node", "server.mjs"]
