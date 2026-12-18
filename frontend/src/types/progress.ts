export type TopicStatus = 'not_started' | 'in_progress' | 'completed' | 'needs_revision'
export type TopicPriority = 'low' | 'medium' | 'high'
export type SearchSort =
  | 'syllabus_order'
  | 'alphabetical'
  | 'recently_updated'
  | 'priority'
  | 'status'

export interface TopicHighlightOut {
  id: string
  title: string
  subject_id: string
  subject_name: string
  unit_id: string
  unit_name: string
  status: TopicStatus | string
  completed_at: string | null
  updated_at: string
}

export interface OverallProgressOut {
  total_subjects: number
  total_units: number
  total_topics: number
  completed_topics: number
  in_progress_topics: number
  not_started_topics: number
  needs_revision_topics: number
  pending_topics: number
  completion_percentage: number
  recently_completed: TopicHighlightOut[]
  needs_revision_list: TopicHighlightOut[]
}

export interface SubjectProgressOut {
  subject_id: string
  subject_name: string
  code: string | null
  color_hex: string | null
  total_units: number
  total_topics: number
  completed_topics: number
  remaining_topics: number
  in_progress_topics: number
  needs_revision_topics: number
  completion_percentage: number
}

export interface UnitProgressOut {
  unit_id: string
  unit_number: number
  unit_name: string
  total_topics: number
  completed_topics: number
  remaining_topics: number
  completion_percentage: number
}

export interface TopicStatusResponse {
  topic_id: string
  status: TopicStatus | string
  started_at: string | null
  completed_at: string | null
  unit_progress: UnitProgressOut
  subject_progress: SubjectProgressOut
  overall_progress: OverallProgressOut
}

export interface TopicTrackingUpdatePayload {
  priority?: TopicPriority
  difficulty?: number
  estimated_minutes?: number | null
  actual_minutes?: number | null
}

export interface TopicTrackingOut {
  id: string
  priority: string
  difficulty: string
  difficulty_rating: number | null
  estimated_minutes: number | null
  actual_minutes: number | null
  updated_at: string
}

export interface TopicNoteOut {
  id: string
  topic_id: string
  title: string | null
  content: string
  created_at: string
  updated_at: string
}

export interface TopicHistoryOut {
  id: string
  previous_status: string | null
  new_status: string
  changed_at: string
}

export interface SearchTopicItem {
  id: string
  title: string
  original_numbering: string | null
  item_type: string
  status: TopicStatus | string
  priority: string
  difficulty: string
  difficulty_rating: number | null
  estimated_minutes: number | null
  actual_minutes: number | null
  subject_id: string
  subject_name: string
  unit_id: string
  unit_name: string
  chapter_id: string | null
  chapter_name: string | null
  note_snippet: string | null
  source_page: number | null
  updated_at: string
}

export interface SearchResultOut {
  items: SearchTopicItem[]
  total: number
  limit: number
  offset: number
}

export interface SearchTopicsParams {
  q?: string
  subject_id?: string
  unit_id?: string
  status?: string
  priority?: string
  difficulty?: string
  needs_revision_only?: boolean
  sort?: SearchSort
  limit?: number
  offset?: number
}
