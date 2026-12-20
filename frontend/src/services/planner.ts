import { API_BASE_URL, apiFetch } from './api'
import type {
  ExamDateCreatePayload,
  ExamDateOut,
  ExamDateUpdatePayload,
  FocusSessionLogPayload,
  GeneratePlanPayload,
  GeneratePlanResponse,
  ListSessionsParams,
  StudyPlanCreatePayload,
  StudyPlanOut,
  StudySessionCreatePayload,
  StudySessionOut,
  StudySessionUpdatePayload,
} from '../types/planner'

export const plannerService = {
  // Exams
  listExams(token: string | null): Promise<ExamDateOut[]> {
    return apiFetch<ExamDateOut[]>('/exams', token)
  },

  createExam(data: ExamDateCreatePayload, token: string | null): Promise<ExamDateOut> {
    return apiFetch<ExamDateOut>('/exams', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  updateExam(
    id: string,
    data: ExamDateUpdatePayload,
    token: string | null,
  ): Promise<ExamDateOut> {
    return apiFetch<ExamDateOut>(`/exams/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  deleteExam(id: string, token: string | null): Promise<{ deleted: boolean; exam_id: string }> {
    return apiFetch<{ deleted: boolean; exam_id: string }>(`/exams/${id}`, token, {
      method: 'DELETE',
    })
  },

  // Plans
  listPlans(token: string | null): Promise<StudyPlanOut[]> {
    return apiFetch<StudyPlanOut[]>('/plans', token)
  },

  createPlan(data: StudyPlanCreatePayload, token: string | null): Promise<StudyPlanOut> {
    return apiFetch<StudyPlanOut>('/plans', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  generatePlan(
    data: GeneratePlanPayload,
    token: string | null,
  ): Promise<GeneratePlanResponse> {
    return apiFetch<GeneratePlanResponse>('/plans/generate', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  deletePlan(id: string, token: string | null): Promise<{ deleted: boolean; plan_id: string }> {
    return apiFetch<{ deleted: boolean; plan_id: string }>(`/plans/${id}`, token, {
      method: 'DELETE',
    })
  },

  // Sessions
  listSessions(
    params: ListSessionsParams,
    token: string | null,
  ): Promise<StudySessionOut[]> {
    const qs = new URLSearchParams()
    if (params.start_date) qs.set('start_date', params.start_date)
    if (params.end_date) qs.set('end_date', params.end_date)
    if (params.status) qs.set('status', params.status)
    if (params.overdue_only) qs.set('overdue_only', 'true')
    qs.set('local_date', new Date().toLocaleDateString('en-CA'))
    const queryStr = qs.toString()
    return apiFetch<StudySessionOut[]>(`/sessions${queryStr ? `?${queryStr}` : ''}`, token)
  },

  createSession(
    data: StudySessionCreatePayload,
    token: string | null,
  ): Promise<StudySessionOut> {
    return apiFetch<StudySessionOut>('/sessions', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  updateSession(
    id: string,
    data: StudySessionUpdatePayload,
    token: string | null,
  ): Promise<StudySessionOut> {
    return apiFetch<StudySessionOut>(`/sessions/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  completeSession(
    id: string,
    actualMinutes: number | null,
    token: string | null,
  ): Promise<StudySessionOut> {
    return apiFetch<StudySessionOut>(`/sessions/${id}/complete`, token, {
      method: 'PATCH',
      body: JSON.stringify({ actual_minutes: actualMinutes }),
    })
  },

  deleteSession(
    id: string,
    token: string | null,
  ): Promise<{ deleted: boolean; session_id: string }> {
    return apiFetch<{ deleted: boolean; session_id: string }>(`/sessions/${id}`, token, {
      method: 'DELETE',
    })
  },

  logFocusSession(
    data: FocusSessionLogPayload,
    token: string | null,
  ): Promise<StudySessionOut> {
    return apiFetch<StudySessionOut>('/sessions/log-focus', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  catchUpSessions(
    token: string | null,
  ): Promise<{ rescheduled_count: number; updated_sessions: StudySessionOut[] }> {
    const localDate = new Date().toLocaleDateString('en-CA')
    return apiFetch<{ rescheduled_count: number; updated_sessions: StudySessionOut[] }>(
      `/sessions/catch-up?local_date=${localDate}`,
      token,
      { method: 'POST' },
    )
  },

  async exportIcs(token: string | null): Promise<void> {
    const headers = new Headers()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }
    const res = await fetch(`${API_BASE_URL}/planner/export-ics`, { headers })
    if (!res.ok) {
      throw new Error(`Failed to export calendar (${res.status})`)
    }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'syllabusflow_schedule.ics'
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  },
}
