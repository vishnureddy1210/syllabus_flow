# SyllabusFlow

SyllabusFlow is an AI-powered academic syllabus parser, study planner, and progress tracker designed to turn static, messy course syllabi into an interactive, structured, and measurable study system.

## Why SyllabusFlow Exists (Main Purpose)

Most students receive syllabi as static PDFs, Word documents, or scanned images—making it tedious to break courses down into trackable topics, plan study time around exams, or remember what needs revision.

SyllabusFlow eliminates manual setup by:
- Automatically extracting the exact **Subject → Unit → Chapter → Topic → Subtopic** hierarchy from uploaded syllabus files.
- Letting students review and verify every extracted item side-by-side with the original document before confirming.
- Turning that verified syllabus into a living workspace for daily progress tracking, weighted exam planning, spaced repetition, focused study sessions, AI-assisted revision, and shareable course templates.

## Common Uses

- **Semester Course Management**: Organize multiple subjects across academic years and semesters with strict completion accounting (`needs_revision` never falsely inflates completion %).
- **Competitive Exam Preparation**: Import large multi-page exam syllabi, prioritize high-difficulty topics, generate weighted daily/weekly study schedules, and catch up automatically when behind.
- **Active Recall & Spaced Repetition**: Review topics with adaptive SM-2 recall ratings (`Hard`, `Good`, `Easy`) that dynamically adjust next review intervals.
- **Focused Study & Time Tracking**: Run persistent Pomodoro (25m), Deep Work (50m), or custom focus timers attached to any topic to log actual study minutes without altering topic completion status.
- **AI-Assisted Revision**: Generate concise topic cheat-sheets (saveable straight to personal notes) and interactive 5-question multiple-choice self-tests with explanations.
- **Peer & Study Group Sharing**: Publish sanitized, read-only syllabus template links (with zero personal notes or progress leaked) that classmates can clone into their own workspace in one click.
- **Reporting & Calendar Sync**: Export progress reports as sanitized CSV or formal PDF files, and export upcoming exams and planned study sessions as RFC 5545 `.ics` calendar files.

## Core Features

- **Document Processing Pipeline**: Magic-byte and ZIP-bomb validation, PyMuPDF digital PDF extraction, selective 300-DPI Tesseract OCR for scanned pages, `python-docx` parsing, and isolated headless LibreOffice `.doc` conversion.
- **Gemini Structured AI Extraction**: Page-anchored (`[PAGE N]`) chunking with per-chunk checkpointing, deterministic boundary reconciliation, duplicate flagging, and an advisory completeness auditor.
- **Persistent Background Worker**: In-process async job queue with `FOR UPDATE SKIP LOCKED` claiming, `run_token` fencing, heartbeats, stale-lease recovery, and exponential retry backoff.
- **Split-Screen Syllabus Review**: Side-by-side signed-URL document preview paired with an interactive tree editor (inline rename, drag-and-drop & Up/Down reorder, transactional move, soft-delete batch & ancestor restore).
- **My Syllabus, Progress & Global Search**: Optimistic status toggles, status transition history, priority/difficulty/time tracking, personal notes, debounced search across all syllabus levels and notes, and a `Ctrl + K` / `Cmd + K` Command Palette.
- **AI Topic Study Assist**: On-demand Gemini cheat-sheets (with one-click **Save to My Notes**) and interactive 5-question MCQ self-tests with instant grading and explanations.
- **Smart Study Planner & Catch-Up Rescheduler**: Exam countdowns, weighted schedule generation using user study preferences, daily/weekly views, one-click **Catch Up Automatically** overdue rescheduling, and `.ics` calendar export.
- **Adaptive Revision Center (SM-2)**: Overdue, due today, upcoming, and recently revised buckets with `Hard` / `Good` / `Easy` recall ratings and automatic interval/ease-factor scheduling.
- **Persistent Focus Timer**: Global floating timer (Pomodoro 25m / Deep Work 50m / Custom) that keeps ticking across pages and logs completed study sessions directly to PostgreSQL.
- **Shareable Syllabus Templates**: Public read-only `/share/:token` pages stripped of personal data, revocable links, and transactional 1-click cloning into a user's workspace.
- **Analytics & Exports**: Interactive Recharts dashboards (subject/unit completion, completion trends, daily study velocity, pending distribution) plus formula-safe CSV and ReportLab PDF exports.
- **Minimal Light & Dark SaaS UI**: Linear/Vercel-inspired design with collapsible desktop sidebar, mobile slide-over drawer, custom SVG favicon, `Inter` typography, `tabular-nums`, and persisted Light/Dark mode.

## Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend Core** | React 19, TypeScript (~5.7), Vite 6, React Router 7 |
| **UI & Styling** | Tailwind CSS v4 (`@tailwindcss/vite`), Radix UI / shadcn-style primitives (`dialog`, `dropdown-menu`, `separator`), `class-variance-authority`, `clsx`, `tailwind-merge`, Lucide React |
| **Charts & Visualization** | Recharts 3 |
| **Backend API** | FastAPI, Python 3.11+, Uvicorn, Pydantic v2, `pydantic-settings`, `GZipMiddleware` |
| **Database & ORM** | Supabase PostgreSQL, SQLAlchemy 2.0 (async `asyncpg`), Alembic migrations (16 normalized tables with composite FKs) |
| **Object Storage** | Private Supabase Storage (via `httpx`, user-scoped paths, short-lived signed URLs) |
| **Authentication** | Clerk (`@clerk/react` frontend + RS256 JWKS verification with `PyJWT[crypto]`, in-memory JWKS/key caching, and clock-skew leeway) |
| **Document Parsing & OCR** | PyMuPDF (`fitz`), `python-docx`, `pytesseract`, Pillow, LibreOffice Writer (headless `.doc` conversion), `python-multipart` |
| **AI Integration** | Google Gemini (`google-genai` structured outputs with configurable primary and fallback models) |
| **Exports & Calendar** | ReportLab (PDF), Python `csv` (formula-injection safe CSV), pure-Python RFC 5545 `.ics` generator |
| **Testing** | `pytest`, `pytest-asyncio`, `httpx` (`ASGITransport`) |
| **Hosting (Free Tier)** | Vercel (Frontend SPA), Render Docker Web Service (Backend + in-process worker) |

## Performance & Reliability

- **Backend**: In-memory Clerk JWKS & parsed RSA key caching (1h TTL), 5-minute user-sync cache to eliminate per-request write/row-lock contention, SQL `GROUP BY` analytics aggregations, `GZipMiddleware` compression, and 10s worker idle polling.
- **Frontend**: Route-level code splitting (`React.lazy` + `Suspense`), lightweight in-memory SWR cache with mutation invalidation, concurrent `Promise.all` data loading, and optimistic UI updates for topic tracking.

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

Run the full backend test suite (57 tests):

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
   - Create a free Supabase project (choose a region close to your users/backend, e.g. `ap-south-1` or matching your Render region).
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
   - `frontend/vercel.json` handles SPA rewrites so direct links and refreshes on `/documents`, `/syllabus`, `/planner`, `/revisions`, `/analytics`, `/settings`, and `/share/:token` work without 404s.

## Additional Documentation

- [System Architecture](docs/architecture.md)
- [Database Schema](docs/database_schema.md)
- [API Documentation](docs/api_documentation.md)
