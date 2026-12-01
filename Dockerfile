# Stage 1: Build React + Tailwind frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python + AI/ML backend serving built frontend & REST API
FROM python:3.12-slim
WORKDIR /app/backend

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m spacy download en_core_web_sm \
    && python -c "import nltk; [nltk.download(p) for p in ('vader_lexicon','punkt','punkt_tab','stopwords')]" \
    && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

COPY backend/ ./
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

RUN mkdir -p uploads ai_cache

ENV FLASK_ENV=production
ENV PORT=5000
EXPOSE 5000

CMD ["sh", "-c", "python -c 'from urllib.parse import urlparse; from config import Config; from database import init_db; from seed import seed_database; u=urlparse(Config.DATABASE_URL); print(f\"Connecting DB host={u.hostname} port={u.port} db={u.path}\", flush=True); init_db(); seed_database(force=False)' && gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 wsgi:app"]
