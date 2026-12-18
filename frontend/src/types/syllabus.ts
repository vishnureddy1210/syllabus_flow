export type TopicItemType =
  | 'topic'
  | 'subtopic'
  | 'practical'
  | 'lab'
  | 'assignment'
  | 'learning_outcome'

export interface TopicTreeOut {
  id: string
  subject_id: string
  unit_id: string
  chapter_id: string | null
  parent_topic_id: string | null
  title: string
  description: string | null
  original_numbering: string | null
  item_type: TopicItemType | string
  status: string
  priority: string
  difficulty: string
  difficulty_rating?: number | null
  estimated_hours: string | number | null
  estimated_minutes?: number | null
  actual_minutes?: number | null
  started_at?: string | null
  completed_at?: string | null
  hierarchy_level: number
  display_order: number
  is_ai_extracted: boolean
  is_verified: boolean
  needs_verification: boolean
  verification_reason: string | null
  is_potential_duplicate: boolean
  source_page: number | null
  source_text: string | null
  is_deleted: boolean
  deleted_at: string | null
  deleted_batch_id: string | null
  subtopics: TopicTreeOut[]
}

export interface ChapterTreeOut {
  id: string
  subject_id: string
  unit_id: string
  chapter_number: number
  title: string
  description: string | null
  topics: TopicTreeOut[]
}

export interface UnitTreeOut {
  id: string
  subject_id: string
  unit_number: number
  title: string
  description: string | null
  weightage_percent: string | number | null
  chapters: ChapterTreeOut[]
  topics: TopicTreeOut[]
}

export interface SubjectTreeOut {
  id: string
  semester_id: string | null
  syllabus_document_id: string | null
  code: string | null
  name: string
  credits: string | number | null
  color_hex: string | null
  instructor: string | null
  units: UnitTreeOut[]
}

export interface AuditMissingSegment {
  source_page: number
  text: string
}

export interface AuditReport {
  potentially_missing_segments: AuditMissingSegment[]
  unverified_count: number
  potential_duplicate_count: number
  total_extracted_topics?: number
  advisory_note?: string
}

export interface SyllabusDraftOut {
  document_id: string
  processing_status: string
  original_filename: string
  subjects: SubjectTreeOut[]
  audit_report: AuditReport | null
}

export interface SubjectUpdatePayload {
  name?: string
  code?: string | null
  credits?: number | null
  instructor?: string | null
}

export interface UnitUpdatePayload {
  title?: string
  unit_number?: number
  description?: string | null
}

export interface ChapterUpdatePayload {
  title?: string
  chapter_number?: number
  description?: string | null
}

export interface TopicCreatePayload {
  subject_id: string
  unit_id: string
  chapter_id?: string | null
  parent_topic_id?: string | null
  title: string
  description?: string | null
  original_numbering?: string | null
  item_type?: TopicItemType
}

export interface TopicUpdatePayload {
  title?: string
  description?: string | null
  original_numbering?: string | null
  item_type?: TopicItemType
  is_verified?: boolean
  needs_verification?: boolean
  verification_reason?: string | null
  is_potential_duplicate?: boolean
}

export interface TopicReorderPayload {
  parent_scope: {
    unit_id: string
    chapter_id?: string | null
    parent_topic_id?: string | null
  }
  ordered_topic_ids: string[]
}

export interface TopicMovePayload {
  target_subject_id: string
  target_unit_id: string
  target_chapter_id?: string | null
  target_parent_topic_id?: string | null
  target_display_order?: number | null
}
