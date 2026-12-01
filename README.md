# NivaranAI — AI Grievance Root-Cause Intelligence & Prevention System

> **Detect → Diagnose → Prevent → Measure → Learn**

A 3-portal, government-grade civic grievance intelligence platform built with React, Tailwind CSS, Leaflet, Chart.js, Python Flask, PostgreSQL, Scikit-learn, spaCy, NLTK, Sentence Transformers (`all-MiniLM-L6-v2`), and OpenCV.

> **Transparency Notice:** Seeded records (`CPG-2026-*`) represent a synthetic CPGRAMS-style dataset (650 records across 12 wards and 8 departments) created for demonstration and model evaluation. Statistical recurrence predictions (`MODEL_ESTIMATE`) and Innovation Lab tools (`SIMULATION`) are explicitly distinguished from confirmed database facts.

---

## Architecture & Modules

### 1. Three Role-Based Portals
- **Citizen Portal:** Multilingual (English, Hindi + regional options), voice-to-text, GPS coordinates, file/image upload with OpenCV inspection, live AI Preview, offline draft saving, tracking by `CPG-2026-*` code, community issue confirmation, resolution verification, reopen flow, and voluntary feedback.
- **Department Portal:** Assigned grievance queue, AI root-cause cluster alerts, SLA breach/escalation checks, resolution evidence upload, preventive action proposals, and department compliance scorecard.
- **Admin Portal:** Live KPI overview, **Prevention Reduction (%)** comparator (`((Baseline - Post) / Baseline) × 100`), Leaflet ward hotspot map, Chart.js analytics, root-cause clusters, `MODEL_ESTIMATE` recurrence predictions, preventive action approvals, Innovation Lab (Digital Twin, DB-grounded AI Copilot, What-If Simulator, Knowledge Graph, Predictive Maintenance), and RBAC/Audit Logs/Neutral Anomaly Queue.

### 2. Core AI/ML Stack
- **Classification:** Scikit-learn TF-IDF + LogisticRegression + spaCy (`en_core_web_sm`) & NLTK bilingual EN/HI keyword extraction ([classifier.py](backend/ai/classifier.py))
- **Semantic Duplicate Detection:** `sentence-transformers/all-MiniLM-L6-v2` 384-dim embeddings + cosine similarity ([semantic.py](backend/ai/semantic.py))
- **Root-Cause Clustering:** `AgglomerativeClustering` on complaint embeddings + TF-IDF n-gram evidence ([clustering.py](backend/ai/clustering.py))
- **Recurrence Risk Prediction:** Scikit-learn `RandomForestClassifier` with explicit `MODEL_ESTIMATE` labeling ([predictor.py](backend/ai/predictor.py))
- **Image Inspection & Sentiment:** OpenCV image quality/feature heuristics ([vision.py](backend/ai/vision.py)) & NLTK VADER sentiment ([sentiment.py](backend/ai/sentiment.py))

---

## Local Setup & Run Instructions

### Prerequisites
- Python 3.11+ (tested on Python 3.14.4 in `backend/.venv`)
- Node.js 20+ & npm
- PostgreSQL 16 (portable binaries located in `.postgres/pgsql/`)

### 1. Configure Environment
Review `backend/.env` (copy from `backend/.env.example` if needed):
```env
DATABASE_URL=postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/grievance_ai
PORT=5000
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

### 2. Start PostgreSQL & Seed Database
```powershell
# Start portable PostgreSQL
.\.postgres\pgsql\bin\postgres.exe -D .postgres\data -p 5432 -h 127.0.0.1

# (First time only) Seed 650 synthetic CPGRAMS complaints & embeddings
cd backend
.\.venv\Scripts\python.exe seed.py
```

### 3. Start Backend API (`http://127.0.0.1:5000`)
```powershell
cd backend
.\.venv\Scripts\python.exe app.py
```

### 4. Start Frontend Dev Server (`http://localhost:5173`)
```powershell
cd frontend
npm install
npm run dev
```

---

## Demo Credentials

| Role | Email | Password |
|---|---|---|
| Citizen | `citizen@nivaran.gov.in` | `Citizen@123` |
| Department (Water Supply) | `water.officer@nivaran.gov.in` | `Officer@123` |
| Department (Sanitation) | `sanitation.officer@nivaran.gov.in` | `Officer@123` |
| Admin | `admin@nivaran.gov.in` | `Admin@123` |

---

## Production Deployment

### Option A: Single-Server Production (Waitress + Built Frontend)
```powershell
# 1. Build React bundle into frontend/dist
cd frontend
npm run build

# 2. Configure production secrets in backend/.env (32+ char SECRET_KEY & JWT_SECRET_KEY)
# 3. Serve both API and React UI on http://0.0.0.0:5000 via Waitress
cd ..\backend
.\.venv\Scripts\python.exe wsgi.py
```

### Option B: Docker Compose (PostgreSQL 16 + Gunicorn + Built Frontend)
```bash
docker compose up --build -d
# App & API available at http://localhost:5000 (auto-initializes and seeds empty DB once)
```

### Option C: Split Hosting (e.g., Render/Railway Backend + Vercel/Netlify Frontend)
- Deploy `backend/` with `gunicorn --bind 0.0.0.0:$PORT --timeout 120 wsgi:app` and managed PostgreSQL (`DATABASE_URL`).
- Run `python seed.py` once after provisioning the database.
- Deploy `frontend/` (`npm run build`, output `dist/`) with `VITE_API_BASE=https://<your-backend-host>/api` and add the frontend URL to `CORS_ORIGINS`.
