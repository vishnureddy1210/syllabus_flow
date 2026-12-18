# SyllabusFlow

SyllabusFlow is an AI-powered academic syllabus parser, study planner, and progress tracker. Students upload course syllabi (PDF, DOCX, DOC, PNG, JPEG), review extracted unit/chapter/topic hierarchies side-by-side with the original document, track topic mastery and personal notes, generate weighted study schedules around exam dates, manage spaced revisions, and export CSV/PDF progress reports.

## Core Features

- **Document Processing Pipeline**: Magic-byte and ZIP-bomb validation, PyMuPDF digital extraction, selective 300-DPI Tesseract OCR for scanned pages, `python-docx` extraction, and headless LibreOffice `.doc` conversion.
- **Gemini Structured AI Extraction**: Page-anchored (`[PAGE N]`) chunking with per-chunk checkpointing, deterministic boundary reconciliation, duplicate flagging, and an advisory completeness auditor.
- **Split-Screen Syllabus Review**: Interactive tree editor (inline rename, drag-and-drop & Up/Down reorder, transactional move, soft-delete batch & ancestor restore) paired with a live signed-URL document preview.
- **Topic Tracker & Global Search**: Strict completion accounting, status history, priority/difficulty/time tracking, personal notes, and debounced search across all syllabus levels and notes.
- **Smart Study Planner & Revision Center**: Exam countdowns, weighted schedule generation, daily/weekly planner views, overdue alerts, and recurring spaced revision schedules.
- **Analytics & Exports**: Interactive Recharts dashboards and sanitized CSV / ReportLab PDF report downloads.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, Recharts, Lucide React |
| Backend | FastAPI, Python 3.11+, SQLAlchemy 2.0 (async `asyncpg`), Alembic |
| Database & Storage | Supabase PostgreSQL + Private Supabase Storage |
| Authentication | Clerk (RS256 JWKS verification + `@clerk/clerk-react`) |
| AI Extraction | Google Gemini (`google-genai` structured outputs) |
| Hosting (Free Tier) | Vercel (Frontend), Render Docker Web Service (Backend) |

## Local Development (Windows PowerShell)

### 1. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env with your Supabase, Clerk, and Gemini credentials
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup

Open a second PowerShell terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
# Edit .env with VITE_API_BASE_URL and VITE_CLERK_PUBLISHABLE_KEY
npm run dev
```

## Testing & Verification

Run the full backend test suite (51 tests):

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Verify the frontend TypeScript check and Vite production bundle:

```powershell
cd frontend
npm run build
```

## Free-Tier Deployment Guide

1. **Supabase**:
   - Create a free Supabase project.
   - Copy the PostgreSQL connection string (`postgresql+asyncpg://...`) for `DATABASE_URL`.
   - Create a **private** Storage bucket named `syllabus-documents` and copy `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`.
2. **Clerk**:
   - Create a Clerk application and copy `VITE_CLERK_PUBLISHABLE_KEY`, `CLERK_ISSUER`, and `CLERK_JWKS_URL`.
   - Add your Vercel production domain to `CLERK_AUTHORIZED_PARTIES`.
3. **Render (`render.yaml`)**:
   - Connect your repository to Render using the root `render.yaml` Blueprint (`plan: free`, `runtime: docker`, `dockerfilePath: ./backend/Dockerfile`).
   - Populate all secret `envVars` (`DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `CLERK_JWKS_URL`, `CLERK_ISSUER`, `CLERK_AUTHORIZED_PARTIES`, `GEMINI_API_KEY`, `CORS_ORIGINS`).
   - Render runs `alembic upgrade head` on startup and checks `/health`.
4. **Vercel (`frontend/vercel.json`)**:
   - Import the `frontend/` directory into Vercel (Vite preset).
   - Set `VITE_API_BASE_URL` to `https://<your-render-service>.onrender.com/api/v1` and `VITE_CLERK_PUBLISHABLE_KEY`.
   - `frontend/vercel.json` handles SPA rewrites so refreshes on `/documents`, `/syllabus`, `/planner`, `/revisions`, `/analytics`, and `/settings` work without 404s.

## Additional Documentation

- [System Architecture](docs/architecture.md)
- [Database Schema](docs/database_schema.md)
- [API Documentation](docs/api_documentation.md)
