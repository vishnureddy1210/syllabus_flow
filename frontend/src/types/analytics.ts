export interface AnalyticsOverallOut {
  total_subjects: number
  total_units: number
  total_topics: number
  completed_topics: number
  in_progress_topics: number
  not_started_topics: number
  needs_revision_topics: number
  completion_percentage: number
  total_study_minutes: number
  completed_sessions_count: number
}

export interface SubjectCompletionItem {
  subject_id: string
  subject_name: string
  code: string | null
  color_hex: string | null
  total_topics: number
  completed_topics: number
  remaining_topics: number
  completion_percentage: number
}

export interface UnitCompletionItem {
  unit_id: string
  subject_id: string
  subject_name: string
  unit_number: number
  unit_name: string
  total_topics: number
  completed_topics: number
  completion_percentage: number
}

export interface PendingByStatus {
  not_started: number
  in_progress: number
  needs_revision: number
}

export interface PendingByPriority {
  high: number
  medium: number
  low: number
}

export interface PendingBySubjectItem {
  subject_name: string
  pending_count: number
}

export interface PendingDistributionOut {
  by_status: PendingByStatus
  by_priority: PendingByPriority
  by_subject: PendingBySubjectItem[]
}

export interface RevisionPerformanceOut {
  total_scheduled: number
  total_revisions_completed: number
  due_today: number
  overdue: number
  upcoming: number
  topics_needing_revision: number
}

export interface AnalyticsSummaryOut {
  overall: AnalyticsOverallOut
  subject_completion: SubjectCompletionItem[]
  unit_completion: UnitCompletionItem[]
  pending_distribution: PendingDistributionOut
  revision_performance: RevisionPerformanceOut
}

export interface DailyActivityPoint {
  date: string
  study_minutes: number
  sessions_completed: number
  topics_completed: number
}

export interface CompletionTrendPoint {
  date: string
  daily_completed: number
  cumulative_completed: number
}
