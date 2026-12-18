# SyllabusFlow API Documentation

Base URL: `/api/v1` (except `GET /health`).
All `/api/v1/*` endpoints require `Authorization: Bearer <Clerk_JWT>` and enforce `user_id` ownership (`404` returned for cross-user IDs).

## Health

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness probe returning `{"status": "ok"}` (unauthenticated). |

## Auth, Profile, Academic Years & Semesters

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/auth/me` | Verify Clerk JWT, sync user & default academic profile, return user record. |
| `GET` | `/api/v1/profile` | Get current user's academic profile. |
| `PUT` | `/api/v1/profile` | Update institution, degree program, branch/major, study hours target, and timezone. |
| `GET` | `/api/v1/academic-years` | List user's academic years. |
| `POST` | `/api/v1/academic-years` | Create an academic year. |
| `PATCH` | `/api/v1/academic-years/{year_id}` | Update an academic year. |
| `DELETE` | `/api/v1/academic-years/{year_id}` | Delete an academic year (cascades semesters). |
| `GET` | `/api/v1/semesters` | List user's semesters. |
| `POST` | `/api/v1/semesters` | Create a semester under an owned academic year. |
| `PATCH` | `/api/v1/semesters/{semester_id}` | Update a semester. |
| `DELETE` | `/api/v1/semesters/{semester_id}` | Delete a semester. |

## Documents

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/documents/upload` | Multipart upload (`file`, optional `semester_id`). Validates magic bytes/size, stores in private bucket, queues processing job. |
| `GET` | `/api/v1/documents` | List user's documents (newest first). |
| `GET` | `/api/v1/documents/{document_id}/status` | Get processing stage, page count, OCR flag, error message, and latest job info. |
| `GET` | `/api/v1/documents/{document_id}/preview-url` | Generate a 300-second signed URL for the original file. |
| `POST` | `/api/v1/documents/{document_id}/retry` | Query `?from_stage=auto\|extract\|ai`. Re-queues document without re-uploading. |
| `GET` | `/api/v1/documents/{document_id}/audit` | Return advisory `audit_report.json` summary and potentially missing segments. |
| `DELETE` | `/api/v1/documents/{document_id}` | Hard-delete DB record and remove original + all artifacts from storage. |

## Syllabus Review & Tree Editing

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/syllabus/{document_id}/draft` | Query `?include_deleted=true`. Return nested subject/unit/chapter/topic tree and audit report. |
| `POST` | `/api/v1/syllabus/{document_id}/confirm` | Transition document from `ready_for_review` to `confirmed`. |
| `GET` | `/api/v1/subjects` | List user's subjects. |
| `GET` | `/api/v1/subjects/{subject_id}/tree` | Query `?include_deleted=false`. Return full nested tree for a subject. |
| `PATCH` | `/api/v1/subjects/{subject_id}` | Update subject metadata inline. |
| `PATCH` | `/api/v1/units/{unit_id}` | Update unit title/number/description inline. |
| `PATCH` | `/api/v1/chapters/{chapter_id}` | Update chapter title/number/description inline. |
| `POST` | `/api/v1/topics` | Create a manual topic or subtopic (`is_ai_extracted=false`). |
| `PATCH` | `/api/v1/topics/{topic_id}` | Inline-edit topic title, metadata, or verification flag. |
| `DELETE` | `/api/v1/topics/{topic_id}` | Soft-delete topic and all descendants with a shared `deleted_batch_id`. |
| `POST` | `/api/v1/topics/{topic_id}/restore` | Restore soft-deleted topic, batch descendants, and deleted ancestors. |
| `POST` | `/api/v1/topics/reorder` | Atomically reorder sibling topics (`FOR UPDATE`). |
| `POST` | `/api/v1/topics/{topic_id}/move` | Transactionally move/reparent topic (rejects circular ancestry with `400`). |

## Progress, Tracking, Notes & Global Search

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/progress/overview` | Overall completion stats, recently completed, and revision reminders. |
| `GET` | `/api/v1/progress/subjects` | Per-subject completion breakdown. |
| `GET` | `/api/v1/progress/units/{subject_id}` | Per-unit completion breakdown for an owned subject. |
| `PATCH` | `/api/v1/topics/{topic_id}/status` | Transition status (`not_started`, `in_progress`, `completed`, `needs_revision`), log history, return recalculated progress. |
| `PATCH` | `/api/v1/topics/{topic_id}/tracking` | Update `priority`, `difficulty` (1–5), `estimated_minutes`, `actual_minutes`. |
| `GET` | `/api/v1/topics/{topic_id}/history` | Get topic status transition history (newest first). |
| `GET` | `/api/v1/topics/{topic_id}/notes` | Get personal note for a topic. |
| `PUT` | `/api/v1/topics/{topic_id}/notes` | Create or update personal note for a topic. |
| `GET` | `/api/v1/search` | Query `?q=&subject_id=&unit_id=&status=&priority=&difficulty=&needs_revision_only=&sort=&limit=50&offset=0`. |

## Study Planner, Exams & Revisions

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/exams` | List upcoming/past exam dates ordered by date with `days_remaining`. |
| `POST` | `/api/v1/exams` | Create an exam date for an owned subject. |
| `PATCH` | `/api/v1/exams/{exam_id}` | Update an exam date. |
| `DELETE` | `/api/v1/exams/{exam_id}` | Delete an exam date. |
| `GET` | `/api/v1/plans` | List user's study plans. |
| `POST` | `/api/v1/plans` | Create a manual study plan. |
| `POST` | `/api/v1/plans/generate` | Generate a weighted study schedule based on exam urgency, priority, difficulty, and daily hours. |
| `PATCH` | `/api/v1/plans/{plan_id}` | Update a study plan. |
| `DELETE` | `/api/v1/plans/{plan_id}` | Delete a study plan. |
| `GET` | `/api/v1/sessions` | Query `?start_date=&end_date=&status=&overdue_only=`. |
| `POST` | `/api/v1/sessions` | Create a study session. |
| `PATCH` | `/api/v1/sessions/{session_id}` | Update/reschedule a study session. |
| `PATCH` | `/api/v1/sessions/{session_id}/complete` | Complete a session and log `actual_minutes` (never auto-completes the topic). |
| `DELETE` | `/api/v1/sessions/{session_id}` | Delete a study session. |
| `GET` | `/api/v1/revisions/dashboard` | Categorized `overdue`, `due_today`, `upcoming`, and `recently_revised` schedules. |
| `POST` | `/api/v1/revisions` | Schedule a topic revision. |
| `PATCH` | `/api/v1/revisions/{revision_id}` | Update revision frequency, date, or notes. |
| `PATCH` | `/api/v1/revisions/{revision_id}/complete` | Mark revised, increment `revision_count`, optionally advance `next_revision_date`. |
| `DELETE` | `/api/v1/revisions/{revision_id}` | Delete a revision schedule. |

## Analytics & Exports

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/analytics/summary` | Query optional `?subject_id=`. Returns overall, subject, unit, pending distribution, and revision performance metrics. |
| `GET` | `/api/v1/analytics/weekly-activity` | Query `?days=14` (7–90). Continuous daily series of study minutes, sessions, and completions. |
| `GET` | `/api/v1/analytics/completion-trend` | Query `?days=30` (7–180). Daily and cumulative completed topics. |
| `GET` | `/api/v1/analytics/export` | Query `?format=csv\|pdf`. Downloads `syllabusflow_report.csv` or `syllabusflow_report.pdf` (`400` for unsupported formats). |
