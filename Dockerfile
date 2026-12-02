# syntax=docker/dockerfile:1

# 1) Build the React frontend
FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2) Python image that runs Flask with gunicorn and serves the built frontend
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=flaskr
WORKDIR /app

COPY flaskr/requirements.txt flaskr/requirements.txt
RUN pip install --no-cache-dir -r flaskr/requirements.txt

COPY flaskr/ flaskr/
COPY data/ data/
COPY --from=frontend /frontend/dist/ flaskr/static/
COPY entrypoint.sh /entrypoint.sh

# Run as an unprivileged user
RUN chmod +x /entrypoint.sh && useradd --create-home appuser
USER appuser

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
