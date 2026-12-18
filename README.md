# AceOS — AI Exam Co-pilot & Research Agent

**Tagline:** *Analyse. Plan. Practise. Ace.*

AceOS is an end-to-end AI exam co-pilot built with **React + Vite + Tailwind CSS** on the frontend and **Python FastAPI + SQLAlchemy 2.x + LangGraph + NVIDIA Nemotron** on the backend. Students upload syllabi, past papers (PYQs), notes, slides, images, audio/video lectures, or web links; inspect a live, human-approved multi-agent research workflow over Server-Sent Events (SSE); review a verified, citation-backed exam intelligence report; study concepts with cognitive error detection, flashcards, quizzes, and short notes; follow a personalized study plan; practice oral exams with Voice Viva; and track real learning progress.

---

## Architecture

```text
+-------------------------------------------------------------------+
|                 Frontend (React + Vite + Tailwind)                |
|  Add Sources -> Choose Outputs -> Live Trace (SSE) -> Report      |
|  Learn (Tutor / Flashcards / Quiz / Notes) | Plan | Viva | Prog   |
+---------------------------------+---------------------------------+
                                  | REST + SSE (X-Device-Id)
                                  v
+-------------------------------------------------------------------+
|                     FastAPI Backend (/backend)                    |
|  - Storage & SSRF Guarded Extractors (PDF/DOCX/PPTX/TXT/Media/URL)|
|  - KeywordRetriever + Citation Verifier (Chunk ID grounding)      |
|  - LangGraph StateGraph + SqliteSaver / PostgresSaver Checkpointer:   |
|      Planner -> [HITL interrupt] -> DocResearcher -> Syllabus     |
|      -> ExamPattern -> Predictor -> Verifier -> Reporter          |
|  - Learn / Flashcards / Quiz / Notes / StudyPlan / Viva / Progress|
+---------------------------------+---------------------------------+
                                  |
          +-----------------------+-----------------------+
          v                                               v
  SQLAlchemy (SQLite / Postgres)               NVIDIA Nemotron API
  + LangGraph Checkpoints + Uploads        (OpenAI-compatible backend only)
```

---

## Prompt-Injection & Security Defenses

1. **Untrusted Data Isolation:** All retrieved document chunks, URLs, and filenames are wrapped inside `<document_data>` / `<evidence>` delimiters with explicit system instructions treating source text strictly as data.
2. **Backend-Only Credentials:** `NVIDIA_API_KEY` lives exclusively in backend environment variables and never reaches the frontend.
3. **Upload & SSRF Guardrails:** File extension + MIME + magic-byte validation, filename sanitization, path-traversal protection, size/page/duration caps, and SSRF validation blocking `file://`, `localhost`, loopback, private, link-local IPs, and unsafe HTTP redirects.
4. **Citation Verification:** Every report claim and prediction is checked against stored `DocumentChunk` rows (`verify_citation_against_db`); unsupported claims are moved to **Open questions**.
5. **Human-in-the-Loop Approvals:** LangGraph pauses via `interrupt()` before executing research plans, and Study Plan regeneration requires explicit user approval when tasks are completed.
6. **Anonymous Device Ownership:** Every session, document, run, plan, viva, and progress record is scoped to the caller's `X-Device-Id` UUID (`403` on cross-device access).

---

## Local Setup

### 1. Backend (`c:\AceOS\backend`)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (`c:\AceOS\frontend`)
```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Sample replay (`GET /api/sample`) and deterministic research/learning fallbacks work without an API key; set `NVIDIA_API_KEY` in `backend/.env` for live NVIDIA Nemotron synthesis.

---

## Deployment Guide

### Backend on Render (`render.yaml`)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check:** `/health`
- **Persistent Storage:** Attach a persistent disk (e.g. `/var/data`) for `UPLOAD_DIR=/var/data/uploads` and configure Supabase **PostgreSQL** Session Pooler via `DATABASE_URL` (auto-normalized to `postgresql+psycopg://` with `DB_SSLMODE=require`), which powers both SQLAlchemy ORM storage and LangGraph `PostgresSaver` checkpoints. Run `alembic upgrade head` before startup and use `python scripts/migrate_sqlite_to_postgres.py` to migrate existing local SQLite data idempotently.
- **CORS:** Set `CORS_ORIGINS=https://your-app.vercel.app`.

### Frontend on Vercel
- Set Root Directory to `frontend`.
- Framework Preset: `Vite` (Build: `npm run build`, Output: `dist`).
- Set environment variable `VITE_API_URL=https://your-render-backend.onrender.com`.
- SPA routes are configured in [frontend/vercel.json](file:///c:/AceOS/frontend/vercel.json).
