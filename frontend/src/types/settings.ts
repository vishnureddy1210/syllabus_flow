export interface AcademicProfileOut {
  id: string
  user_id: string
  institution_name: string | null
  degree_program: string | null
  branch_or_major: string | null
  current_semester_number: number | null
  target_gpa: string | number | null
  daily_study_hours_target: string | number
  timezone: string
  preferences: Record<string, unknown>
  default_daily_hours: number
  default_revision_frequency_days: number
  default_topic_minutes: number
  created_at: string
  updated_at: string
}

export interface AcademicProfileUpdatePayload {
  institution_name?: string | null
  degree_program?: string | null
  branch_or_major?: string | null
  current_semester_number?: number | null
  target_gpa?: number | null
  daily_study_hours_target?: number | null
  timezone?: string
  default_daily_hours?: number
  default_revision_frequency_days?: number
  default_topic_minutes?: number
}

export interface AcademicYearOut {
  id: string
  user_id: string
  name: string
  start_date: string | null
  end_date: string | null
  is_current: boolean
  created_at: string
  updated_at: string
}

export interface AcademicYearCreatePayload {
  name: string
  start_date?: string | null
  end_date?: string | null
  is_current?: boolean
}

export interface SemesterOut {
  id: string
  user_id: string
  academic_year_id: string
  name: string
  semester_number: number | null
  start_date: string | null
  end_date: string | null
  is_current: boolean
  created_at: string
  updated_at: string
}

export interface SemesterCreatePayload {
  academic_year_id: string
  name: string
  semester_number?: number | null
  start_date?: string | null
  end_date?: string | null
  is_current?: boolean
}
