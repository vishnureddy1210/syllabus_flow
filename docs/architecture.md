# SyllabusFlow System Architecture

## 1. High-Level Overview

SyllabusFlow is a 100% free-tier compatible SaaS platform built with a decoupled frontend and backend:

- **Frontend (Vercel)**: React 19 + TypeScript + Vite + Tailwind CSS + Recharts, authenticating users via Clerk (`@clerk/clerk-react`) and communicating with the backend over HTTPS with Clerk Bearer JWTs.
- **Backend API & Worker (Render)**: FastAPI + SQLAlchemy 2.0 (async `asyncpg`) + Alembic. An in-process `DocumentWorker` runs inside FastAPI's `lifespan` context so no separate paid worker dyno or Redis broker is required.
- **Database & Private Object Storage (Supabase)**:
  - **PostgreSQL** stores all 16 normalized tables, persistent job queue rows (`document_processing_jobs`), and lightweight artifact pointers.
  - **Private Supabase Storage Bucket** (`syllabus-documents`) stores original uploaded files and stage artifacts (`raw_pages.json`, `chunks/chunk_i.json`, `reconciled_draft.json`, `audit_report.json`).
- **Authentication (Clerk)**: RS256 JWT verification via cached JWKS (`app/core/security.py`) with automatic key-rotation refresh on unknown `kid`, validating `iss`, `exp`, `nbf`, and `azp`. User records and default `academic_profiles` are synced atomically via PostgreSQL `INSERT ... ON CONFLICT` (`app/api/deps.py`).
- **AI Extraction (Google Gemini)**: `google-genai` (`GeminiSyllabusClient` in `app/ai/gemini_client.py`) using structured JSON outputs (`response_schema=ChunkExtractionResult`) with exponential backoff and automatic fallback to `GEMINI_FALLBACK_MODEL`.

## 2. Document Processing Pipeline

```
Upload (POST /api/v1/documents/upload)
  │  Validates size (<= 25 MB), magic bytes, ZIP-bomb ratio, extension match
  │  Stores original in {user_id}/{document_id}/original/{sanitized_filename}
  │  Creates syllabus_documents + document_processing_jobs (status='queued')
  ▼
Stage 1: Text & OCR Extraction (extracting_text)
  │  • Legacy .doc -> isolated headless LibreOffice (.docx)
  │  • Digital PDF -> PyMuPDF (<= 150 pages); selective 300-DPI Tesseract OCR only on low-text pages
  │  • Scanned PNG/JPG -> Tesseract OCR
  │  • DOCX -> python-docx preserving headings, lists, and tables
  │  Saves {user_id}/{document_id}/artifacts/raw_pages.json
  ▼
Stage 2: Page-Aware AI Parsing (ai_parsing)
  │  Injects [PAGE N] anchors and splits into overlapping ~14,000-char chunks
  │  Per-chunk checkpointing in chunks_manifest & artifacts/chunks/chunk_{i}.json
  ▼
Stage 3: Deterministic Reconciliation & Atomic Staging (reconciling)
  │  Stitches split units/chapters, deduplicates overlap boundaries, flags true duplicates
  │  Saves artifacts/reconciled_draft.json
  │  Replaces staged subjects/syllabus_units/chapters/topics in a single DB transaction
  ▼
Stage 4: Completeness Auditing (auditing -> ready_for_review)
  │  Compares candidate raw lines against reconciled hierarchy -> artifacts/audit_report.json
  │  Transitions document to ready_for_review (explicit user confirmation -> confirmed)
```

### Worker Reliability: `run_token` Fencing & Stale Lease Recovery

- **Claiming**: `DocumentWorker` claims one job at a time using PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` where `status = 'queued'` (and `next_retry_at <= NOW()`) OR an active stage has an expired lease (`lease_expires_at < NOW()`).
- **Fencing**: Each claim assigns a fresh UUID `run_token`, sets `lease_expires_at = NOW() + WORKER_LEASE_SECONDS`, and renews it every `WORKER_HEARTBEAT_SECONDS`. Every status/checkpoint update filters `WHERE id = :job_id AND run_token = :run_token`, preventing zombie workers from overwriting reclaimed jobs.
- **Retries**: Failed jobs retry with exponential backoff up to `max_attempts`; `POST /api/v1/documents/{id}/retry?from_stage=auto|extract|ai` resumes from saved `raw_pages.json` and completed chunks.

## 3. Security & Isolation Model

- **Tenant Isolation**: Every table carries `user_id` (indexed). `UserScopedRepository` (`app/repositories/base.py`) and service-layer queries filter by `user_id = current_user.id`, returning `404 Not Found` for cross-user resource IDs.
- **Private Storage**: Uploaded documents are never publicly readable; previews use short-lived signed URLs (`expires_in=300` seconds) generated server-side after ownership verification.
- **Export Hardening**: CSV exports (`app/utils/exporters.py`) sanitize cells starting with `=`, `+`, `-`, or `@` by prefixing `'` to prevent spreadsheet formula injection.
