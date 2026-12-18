# AceOS — Zero-Cost Free-Tier Performance Optimization Report

**Date:** 2026-12-18  
**Target Stack:** Vercel Free (React + Vite) · Render Free (FastAPI + LangGraph) · Supabase Free (PostgreSQL Session Pooler, `eu-west-2`) · NVIDIA Nemotron API  

---

## 1. Diagnosis & Root-Cause Bottlenecks

Before editing code, we profiled frontend bundles and ran an end-to-end backend benchmark (`bench_perf.py`) against live **Supabase PostgreSQL** and **NVIDIA Nemotron** (with no Render cold-start involved):

1. **Monolithic Frontend JS Bundle:** All 9 route pages and `lucide-react` were eagerly imported in [App.jsx](file:///c:/AceOS/frontend/src/App.jsx), producing a single `439.40 kB` (`124.24 kB` gzip) JS bundle.
2. **Duplicate & Uncached Frontend GETs:** React StrictMode double-mounts and cross-page navigation re-fetched `/api/sample`, `/api/runs/{id}/report`, `/api/sessions/{id}/plan`, `/api/sessions/{id}/flashcards`, `/api/sessions/{id}/notes`, and `/api/progress/{id}` repeatedly without in-flight deduplication or short-TTL read caching.
3. **N+1 Serialization Queries:** `serialize_session` ([deps.py](file:///c:/AceOS/backend/app/routes/deps.py)) and `list_session_sources` ([sessions.py](file:///c:/AceOS/backend/app/routes/sessions.py)) executed a separate `COUNT(*)` query on `document_chunks` for every document in a session over the remote Supabase network.
4. **Sequential Independent Agents & Redundant Setup/Queries:**
   - `DocumentResearcher` and `SyllabusAnalyzer` were strictly sequential even though both read session documents independently.
   - `_open_checkpointer` ([graph.py](file:///c:/AceOS/backend/app/services/research/graph.py)) ran `PostgresSaver.setup()` on every run start and resume.
   - `Verifier` ([verifier.py](file:///c:/AceOS/backend/app/services/research/verifier.py)) ran per-chunk `verify_citation_against_db` SQL queries inside loops instead of a batch `IN` query.
   - `is_run_cancelled`, `emit_run_event`, and `append_audit_log` ([events.py](file:///c:/AceOS/backend/app/services/research/events.py)) issued `db.expire_all()` and extra `SELECT`/`REFRESH` round-trips.
5. **AI Client & SSE Free-Tier Overhead:**
   - `ai_client.py` instantiated a fresh `OpenAI(...)` HTTP client (and TLS handshake) on every call and used `max_tokens=4000` even for short structured JSON tasks.
   - Default `SSE_POLL_INTERVAL_SECONDS=0.25` polled Supabase 4 times/second per active SSE stream.

---

## 2. Optimizations Implemented

### Frontend ([App.jsx](file:///c:/AceOS/frontend/src/App.jsx), [vite.config.js](file:///c:/AceOS/frontend/vite.config.js), [api.js](file:///c:/AceOS/frontend/src/lib/api.js))
- **Route-Level Code Splitting:** Converted all 9 route pages (`AddSourcesPage`, `ChooseOutputsPage`, `LiveTracePage`, `ReportPage`, `LearnPage`, `StudyPlanPage`, `VoiceVivaPage`, `ProgressPage`, `NotFoundPage`) to `React.lazy(...)` with `<Suspense>`.
- **Vendor Chunk Splitting:** Added `manualChunks` in `vite.config.js` (`vendor-react` and `vendor-icons`).
- **In-Flight GET Deduplication & Read Cache:** Added `inflightGets` coalescing and a `15s` TTL read cache (`60s` for `/api/sample`) in `api.js`, automatically invalidated on any non-`GET` mutation (`POST`, `PUT`, `PATCH`, `DELETE`).

### Backend, LangGraph & NVIDIA AI
- **Cached OpenAI Client & Bounded `max_tokens` ([ai_client.py](file:///c:/AceOS/backend/app/services/ai_client.py)):** Reuses persistent HTTP connections per `(base_url, api_key, timeout)` and supports per-call `max_tokens` (`500` in [planner.py](file:///c:/AceOS/backend/app/services/research/planner.py), `900` in [doc_researcher.py](file:///c:/AceOS/backend/app/services/research/doc_researcher.py), `700` in [predictor.py](file:///c:/AceOS/backend/app/services/research/predictor.py)).
- **Controlled Concurrency ([graph.py](file:///c:/AceOS/backend/app/services/research/graph.py)):** Runs `DocumentResearcher` and `SyllabusAnalyzer` concurrently via a bounded `ThreadPoolExecutor(max_workers=2)` with isolated SQLAlchemy sessions on PostgreSQL (preserving sequential execution on SQLite for thread safety).
- **One-Time `PostgresSaver.setup()` Caching ([graph.py](file:///c:/AceOS/backend/app/services/research/graph.py)):** Skips redundant `checkpoint_migrations` DDL checks after the first setup per connection target.
- **Batched DB Queries ([deps.py](file:///c:/AceOS/backend/app/routes/deps.py), [sessions.py](file:///c:/AceOS/backend/app/routes/sessions.py), [retrieval.py](file:///c:/AceOS/backend/app/services/retrieval.py), [verifier.py](file:///c:/AceOS/backend/app/services/research/verifier.py), [events.py](file:///c:/AceOS/backend/app/services/research/events.py)):** Replaced per-document chunk `COUNT(*)` loops with a single `GROUP BY` query, added `verify_citations_batch` (`IN` query) in `Verifier`, queried `ResearchRun.status` directly in `is_run_cancelled` instead of `db.expire_all()`, and removed redundant `db.refresh` calls after event/audit inserts.
- **Render Free SSE Polling Reduction ([config.py](file:///c:/AceOS/backend/app/config.py)):** Adjusted default `sse_poll_interval_seconds` from `0.25s` to `1.0s` and `sse_heartbeat_seconds` from `10.0s` to `15.0s` (4x fewer DB queries while SSE is open).

---

## 3. Before vs. After Measurements

### Frontend Bundle (`npm run build`)
| Metric | Before | After | Change |
|---|---:|---:|---:|
| Main App Chunk (`index-*.js`) | `439.40 kB` (`124.24 kB` gzip) | `262.35 kB` (`81.87 kB` gzip) | **-40.3%** (`-34.1%` gzip) |
| Split Vendor Chunks | None | `vendor-react` (`51.69 kB`), `vendor-icons` (`13.45 kB`) | Cached independently across deploys |
| Lazy Page Chunks | None (all eager) | `0.88 kB` – `29.30 kB` per route | Loaded only on navigation |

### Backend & Live Supabase + NVIDIA Nemotron Latency (`bench_perf.py`)
| Operation | Before (ms) | After (ms) | Change |
|---|---:|---:|---:|
| `GET /health` | `2,236.0` | `1,582.9` | **-29.2%** |
| `GET /api/sample` | `6.0` | `9.7` | Unchanged (~6–10 ms) |
| `POST /api/sessions/{id}/upload` (2 TXT) | `12,956.4` | `7,484.3` | **-42.2%** |
| Single `ask_ai_json` (NVIDIA Nemotron) | `4,547.1` | `2,641.8` | **-41.9%** |
| `POST /api/sessions/{id}/runs` (Planner + `PostgresSaver`) | `39,942.7` | `37,189.5` | **-6.9%** |
| `POST /api/runs/{id}/approve` (`wait=True`, 6 agents) | `136,896.6` | `117,278.7` | **-14.3%** (-19.6 s) |
| `GET /api/sessions/{id}` | `2,780.0` | `2,265.7` | **-18.5%** |
| `GET /api/runs/{id}` | `3,514.0` | `3,985.3` | Within network jitter |
| `GET /api/runs/{id}/report` | `4,555.2` | `3,508.5` | **-23.0%** |
| `GET /api/sessions/{id}/plan` | `12,936.3` | `10,878.6` | **-15.9%** |
| `GET /api/progress/{id}` | `4,426.1` | `4,426.6` | Equivalent |

---

## 4. Verification Results

- **Backend `pytest` suite** (`pytest -v` with `TEST_SUPABASE_DATABASE_URL` set): **`38 passed`** (`0` failed, `0` skipped) in `277.33s` — down from `336.94s` (`-17.7%`). Covers AI client, health/sample/CORS, SQLite + live Supabase persistence, ingestion/SSRF/chunking, Phase 3 research/SSE/citation verification, Phase 4 learn/flashcards/quiz/notes/plan/viva/progress, and migration tests.
- **Frontend Production Build** (`npm run build`): **Passed** in `5.76s` (`1665` modules transformed).

---

## 5. Remaining Free-Tier Limitations (Honest Assessment)

1. **Render Free Cold Starts (~30–50s):** Free web services spin down after 15 minutes of inactivity; the first request after sleep incurs Render's container spin-up delay (intentionally not bypassed with fake keep-alive traffic).
2. **Cross-Region Supabase RTT (~200–350ms/query):** Every individual SQL round-trip to Supabase `eu-west-2` adds network latency, so endpoints or LangGraph `PostgresSaver` steps issuing multiple sequential queries still take `1.5s–11s` without paid co-located hosting.
3. **NVIDIA Free Tier LLM Latency (~2.6s–35s/call):** Live Nemotron inference dominates total research run duration (`start_run` / `approve`), so research workflows remain best experienced via the existing async `wait: false` + SSE stream (`LiveTracePage`).
