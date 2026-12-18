# All-in-one production image for single-container hosting (Render, Railway, Fly, etc.):
# React agent console is built here and served by Django/WhiteNoise at /console/,
# so the console and the API share one origin (no CORS, CSRF/JWT work unchanged).
# The multi-container stack (Nginx + web + scheduler) stays in docker-compose.yml.

# --- 1. build the React console ---
FROM node:20-alpine AS console
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- 2. compile Python wheels ---
FROM python:3.12-slim AS wheels
WORKDIR /w
COPY backend/requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

# --- 3. runtime ---
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_DEBUG=0 MEDIA_ROOT=/srv/media
RUN useradd --create-home app && mkdir -p /srv/media && chown app /srv/media
WORKDIR /app
COPY --from=wheels /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels
COPY backend/ ./
COPY --from=console /app/dist ./console_build/console
RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --noinput && chmod +x start.sh
USER app
EXPOSE 8000
CMD ["./start.sh"]
