# SyllabusFlow Database Schema

All 16 tables are defined in `backend/app/models/all_models.py` using SQLAlchemy 2.0 async ORM, UUID primary keys, UTC timestamps (`created_at`, `updated_at`), and indexed `user_id` foreign keys.

## Tables Overview

| Table | Purpose | Key Columns & Constraints |
|---|---|---|
| `users` | Synced Clerk user accounts | `clerk_user_id` (unique, indexed), `email`, `full_name`, `is_active` |
| `academic_profiles` | Per-user academic preferences | `user_id` (unique FK → `users.id`), `institution_name`, `degree_program`, `branch_or_major`, `daily_study_hours_target`, `timezone`, `preferences` (JSONB) |
| `academic_years` | User academic year definitions | `user_id` (indexed FK), `name`, `start_date`, `end_date`, `is_current` |
| `semesters` | Semesters within academic years | `user_id` (indexed FK), `academic_year_id` (FK → `academic_years.id` CASCADE), `name`, `semester_number` |
| `syllabus_documents` | Uploaded syllabus metadata & artifact paths | `user_id`, `semester_id`, `storage_path`, `raw_pages_path`, `chunks_manifest` (JSONB), `reconciled_draft_path`, `audit_report_path`, `processing_status`, `last_completed_stage`, `page_count`, `is_ocr_used`, `error_message` |
| `document_processing_jobs` | Persistent background job queue | `document_id` (FK CASCADE), `status`, `idempotency_key` (unique), `run_token` (UUID), `heartbeat_at`, `lease_expires_at`, `attempt_count`, `max_attempts`, `next_retry_at` |
| `subjects` | Extracted or manual subjects | `user_id`, `semester_id`, `syllabus_document_id`, `code`, `name`, `credits`, `color_hex`, `is_archived` (indexed) |
| `syllabus_units` | Units within a subject | `subject_id` (FK CASCADE), `unit_number`, `title`, `UniqueConstraint(id, subject_id)` |
| `chapters` | Optional chapters within a unit | `subject_id`, `unit_id`, `chapter_number`, `title`, composite FK `(unit_id, subject_id)` → `syllabus_units`, `UniqueConstraint(id, unit_id, subject_id)` |
| `topics` | Hierarchical topics & subtopics | Composite FKs to `syllabus_units` and `chapters`; self-FK `parent_topic_id` with `CheckConstraint(parent_topic_id IS NULL OR parent_topic_id <> id)`; status/priority/difficulty checks; `hierarchy_level`, `display_order`, `is_ai_extracted`, `is_verified`, `needs_verification`, `is_potential_duplicate`, `source_page`, `source_text`, `difficulty_rating`, `estimated_minutes`, `actual_minutes`, `started_at`, `completed_at`, `is_deleted`, `deleted_at`, `deleted_batch_id` |
| `topic_status_history` | Audit log of topic status changes | `topic_id` (FK CASCADE), `old_status`, `new_status`, `changed_at` |
| `topic_notes` | Personal markdown/text notes per topic | `topic_id` (FK CASCADE), `title`, `content` |
| `exam_dates` | Upcoming exam deadlines | `subject_id` (FK CASCADE), `exam_type`, `title`, `exam_date` (indexed) |
| `study_plans` | Manual & generated study plans | `subject_id`, `title`, `start_date`, `end_date`, `status`, `is_ai_generated`, `daily_hours_target` |
| `study_sessions` | Scheduled & completed study blocks | `study_plan_id` (FK CASCADE), `topic_id` (FK SET NULL), `scheduled_date` (indexed), `planned_minutes`, `actual_minutes`, `status` (indexed), `started_at`, `completed_at` |
| `revision_schedules` | Spaced topic revision schedules | `topic_id` (FK CASCADE), `next_revision_date` (indexed), `frequency_days`, `revision_count`, `last_revised_at`, `status`, `notes` |

## Key Integrity & Soft-Delete Guarantees

- **Composite Hierarchy Keys**: `chapters` and `topics` enforce composite foreign keys `(unit_id, subject_id)` and `(chapter_id, unit_id, subject_id)` so a topic can never reference a chapter from a different unit or a unit from a different subject.
- **Batch Soft-Delete & Restore**: Soft-deleting a parent topic assigns a shared `deleted_batch_id` (UUID) across the topic and all recursive CTE descendants. Restoring a topic restores its batch descendants as well as any soft-deleted ancestors so active topics are never orphaned.
- **Strict Completion Accounting**: Only `topics.status = 'completed'` counts as completed; `needs_revision` is excluded from completed counts and clears `completed_at`.
