FROM node:20-alpine AS frontend-build
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app/backend
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=frontend-build /frontend/dist /app/frontend/dist

ENV PYTHONUNBUFFERED=1 \
    DB_PATH=/var/data/app.db \
    CHROMA_DIR=/var/data/chroma \
    UPLOAD_DIR=/var/data/uploads \
    FRONTEND_DIST_DIR=/app/frontend/dist \
    HF_HOME=/var/data/huggingface

VOLUME ["/var/data"]
EXPOSE 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
