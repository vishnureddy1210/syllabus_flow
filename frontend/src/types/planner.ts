export interface ExamDateOut {
  id: string
  subject_id: string
  subject_name: string
  title: string
  exam_date: string
  exam_type: string
  location: string | null
  notes: string | null
  days_remaining: number
  created_at: string
  updated_at: string
}

export interface ExamDateCreatePayload {
  subject_id: string
  title: string
  exam_date: string
  exam_type: string
  location?: string | null
  notes?: string | null
}

export interface ExamDateUpdatePayload {
  title?: string
  exam_date?: string
  exam_type?: string
  location?: string | null
  notes?: string | null
}

export interface StudyPlanOut {
  id: string
  subject_id: string | null
  title: string
  start_date: string
  end_date: string
  status: string
  is_ai_generated: boolean
  daily_hours_target: string | number | null
  created_at: string
  updated_at: string
}

export interface StudyPlanCreatePayload {
  title: string
  subject_id?: string | null
  start_date: string
  end_date: string
  daily_hours_target?: number | null
}

export interface GeneratePlanPayload {
  title: string
  subject_ids?: string[] | null
  start_date: string
  end_date: string
  daily_hours_target: number
  include_needs_revision?: boolean
}

export interface StudySessionOut {
  id: string
  study_plan_id: string | null
  topic_id: string | null
  title: string | null
  scheduled_date: string | null
  planned_minutes: number
  actual_minutes: number | null
  status: 'planned' | 'in_progress' | 'completed' | 'skipped' | string
  started_at: string | null
  completed_at: string | null
  notes: string | null
  topic_title: string | null
  subject_name: string | null
  unit_name: string | null
  topic_status: string | null
  is_overdue: boolean
}

export interface StudySessionCreatePayload {
  study_plan_id?: string | null
  topic_id?: string | null
  title?: string | null
  scheduled_date: string
  planned_minutes: number
  notes?: string | null
}

export interface StudySessionUpdatePayload {
  title?: string | null
  scheduled_date?: string
  planned_minutes?: number
  status?: 'planned' | 'in_progress' | 'completed' | 'skipped'
  notes?: string | null
}

export interface GeneratePlanResponse {
  plan: StudyPlanOut
  sessions: StudySessionOut[]
  estimated_completion_date: string | null
  total_topics_scheduled: number
  unscheduled_topics_count: number
  warning: string | null
}

export interface ListSessionsParams {
  start_date?: string
  end_date?: string
  status?: string
  overdue_only?: boolean
}

export type RevisionRating = 'hard' | 'good' | 'easy'

export interface FocusSessionLogPayload {
  topic_id: string
  duration_minutes: number
  notes?: string | null
}

export interface RevisionOut {
  id: string
  topic_id: string
  topic_title: string
  subject_name: string
  unit_name: string
  next_revision_date: string | null
  frequency_days: number
  interval_days: number
  ease_factor: number
  revision_count: number
  last_revised_at: string | null
  status: string
  notes: string | null
  created_at: string
  updated_at: string
}

export interface RevisionCreatePayload {
  topic_id: string
  next_revision_date: string
  frequency_days?: number
  notes?: string | null
}

export interface RevisionUpdatePayload {
  next_revision_date?: string
  frequency_days?: number
  status?: 'scheduled' | 'completed' | 'paused'
  notes?: string | null
}

export interface RevisionDashboardOut {
  due_today: RevisionOut[]
  overdue: RevisionOut[]
  upcoming: RevisionOut[]
  recently_revised: RevisionOut[]
}
