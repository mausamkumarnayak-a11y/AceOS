# AceOS Backend (Phase 2A + Phase 2B: Foundation & Document Ingestion)

FastAPI + SQLAlchemy 2.x + Document Ingestion + NVIDIA Nemotron backend for **AceOS** (*"Analyse. Plan. Practise. Ace."*).

## 1. Local Installation & Virtual Environment

From `c:\AceOS\backend`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Optional System Dependencies (OCR, Audio, Video)

Core extraction for **PDF, DOCX, PPTX, TXT, and Website URLs** works out of the box with `requirements.txt` and requires no AI API keys.

For optional media/OCR features:
1. **Image & Scanned PDF OCR (`pytesseract` + Tesseract):**
   - Install Tesseract OCR binary (Windows: UB-Mannheim installer; macOS: `brew install tesseract`; Ubuntu: `sudo apt install tesseract-ocr`).
   - Install Python binding: `pip install pytesseract`.
   - Optionally set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env`.
   - If absent, images are still preserved as sources and PDFs/images gracefully report that OCR is unavailable.
2. **Audio Transcription (`faster-whisper`):**
   - Install CPU transcription package: `pip install faster-whisper`.
   - Runs on CPU (`WHISPER_COMPUTE_TYPE=int8`, `WHISPER_MODEL=tiny` by default) and is lazy-loaded only when an audio/video file is transcribed (never at startup).
3. **Video Audio Extraction (`FFmpeg`):**
   - Install FFmpeg (`winget install Gyan.FFmpeg` / `brew install ffmpeg` / `apt install ffmpeg`) or set `FFMPEG_PATH`.
   - Used to extract 16 kHz mono WAV audio before passing to the audio transcription service.

## 3. Environment Configuration

Copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
```

Key variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./aceos.db` | SQLite locally; set `postgresql://...` for Postgres (Neon/Supabase) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |
| `UPLOAD_DIR` | `./uploads` | Local file storage directory (DB stores references only) |
| `MAX_UPLOAD_SIZE_MB` | `25` | Max file upload size in MB |
| `MAX_SOURCES_PER_SESSION` | `10` | Max sources per study session |
| `MAX_PDF_PAGES` | `150` | Max pages allowed per PDF |
| `MAX_MEDIA_DURATION_SECONDS` | `1800` | Max audio/video duration (30 min) |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `900` / `150` | Intelligent chunking size & overlap in characters |
| `OCR_ENABLED` | `true` | Toggle OCR for images and scanned PDF pages |
| `URL_TIMEOUT_SECONDS` | `15` | Timeout for external webpage fetches |
| `MAX_URL_RESPONSE_BYTES` | `2097152` | Max webpage download size (2 MB) |
| `NVIDIA_API_KEY` | *(empty)* | NVIDIA Build API key (optional for sample mode and ingestion) |

## 4. Running the Backend

From `c:\AceOS\backend` (with `.venv` activated):

```powershell
uvicorn app.main:app --reload --port 8000
```

Interactive OpenAPI docs: `http://localhost:8000/docs`.

## 5. Implemented Endpoints (Phase 2A + Phase 2B + Phase 3)

- `GET /health` — Service, DB connectivity, and `ai_configured` status.
- `GET /api/sample` — Preseeded Data Structures payload matching `frontend/src/lib/sampleData.js`.
- `POST /api/sessions` — Create study session bound to `X-Device-Id`.
- `GET /api/sessions/{id}` — Retrieve study session + sources (device ownership verified).
- `POST /api/sessions/{id}/upload` — Upload & ingest PDF, DOCX, PPTX, TXT, PNG/JPG, MP3/WAV/M4A, MP4/MOV.
- `POST /api/sessions/{id}/urls` — SSRF-protected webpage fetch & chunking.
- `GET /api/sessions/{id}/sources` — List all sources in a session.
- `DELETE /api/sessions/{id}/sources/{document_id}` — Delete source, chunks, and stored file.
- `GET /api/documents/{id}` — Retrieve safe document metadata (no internal paths).
- `GET /api/documents/{id}/chunks` — Retrieve ordered extracted chunks with page/slide/question/marks metadata.
- `GET /api/sources/{id}` — Retrieve source metadata + chunks.
- `POST /api/sessions/{id}/runs` — Start LangGraph research run (pauses at plan approval).
- `GET /api/runs/{id}` — Retrieve run state, plan, events, approval/question status, and audit log.
- `PUT /api/runs/{id}/plan` — Edit/reorder/rename plan steps.
- `POST /api/runs/{id}/approve` — Approve or reject plan and resume LangGraph checkpoint.
- `POST /api/runs/{id}/answer` — Answer unresolved metadata question (e.g. missing paper year).
- `POST /api/runs/{id}/stop` — Cancel an active or paused research run.
- `GET /api/runs/{id}/events` — Stream persisted workflow events over SSE (`Last-Event-ID` & `after_seq`).
- `GET /api/runs/{id}/report` — Retrieve verified exam intelligence report and citations.
- `POST /api/sessions/{id}/followup` — Grounded follow-up Q&A with verified citations.

## 6. Running Tests

From `c:\AceOS\backend`:

```powershell
pytest -v
```
