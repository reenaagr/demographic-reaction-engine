# syntax=docker/dockerfile:1.7

# ── Stage 1: build React/Vite frontend from web-app/ ──
FROM node:20-slim AS frontend
WORKDIR /web-app
COPY web-app/package.json web-app/package-lock.json ./
RUN npm ci
COPY web-app/ ./
RUN npx vite build

# ── Stage 2: Python runtime — FastAPI serving the static dist ──
FROM python:3.12-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./
COPY --from=frontend /web-app/dist ./dist

EXPOSE 8080
CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT}"]
