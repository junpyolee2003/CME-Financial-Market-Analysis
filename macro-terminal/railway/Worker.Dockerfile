FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates openssl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY package*.json ./
COPY prisma ./prisma
COPY prisma.config.ts ./
RUN npm ci
COPY ingestion/requirements*.txt ./ingestion/
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r ingestion/requirements-production.txt
COPY . .
ENV PATH="/opt/venv/bin:$PATH"
ENV NODE_ENV=production PYTHONUNBUFFERED=1
# Railway's mounted volume starts root-owned. Credentials are runtime Variables only.
# Telethon restricts /data/telegram to 0700 and session files to 0600.
CMD ["node", "railway/start-worker.mjs"]
