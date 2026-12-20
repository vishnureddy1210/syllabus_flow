import { apiFetch } from './api'
import type {
  RevisionCreatePayload,
  RevisionDashboardOut,
  RevisionOut,
  RevisionRating,
  RevisionUpdatePayload,
} from '../types/planner'

export const revisionsService = {
  getRevisionDashboard(token: string | null): Promise<RevisionDashboardOut> {
    const localDate = new Date().toLocaleDateString('en-CA')
    return apiFetch<RevisionDashboardOut>(
      `/revisions/dashboard?local_date=${localDate}`,
      token,
    )
  },

  createRevision(data: RevisionCreatePayload, token: string | null): Promise<RevisionOut> {
    return apiFetch<RevisionOut>('/revisions', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  updateRevision(
    id: string,
    data: RevisionUpdatePayload,
    token: string | null,
  ): Promise<RevisionOut> {
    return apiFetch<RevisionOut>(`/revisions/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  completeRevision(
    id: string,
    scheduleNext: boolean,
    notes: string | null,
    token: string | null,
    rating?: RevisionRating | null,
  ): Promise<RevisionOut> {
    return apiFetch<RevisionOut>(`/revisions/${id}/complete`, token, {
      method: 'PATCH',
      body: JSON.stringify({
        schedule_next: scheduleNext,
        notes,
        rating: rating ?? null,
      }),
    })
  },

  deleteRevision(
    id: string,
    token: string | null,
  ): Promise<{ deleted: boolean; revision_id: string }> {
    return apiFetch<{ deleted: boolean; revision_id: string }>(`/revisions/${id}`, token, {
      method: 'DELETE',
    })
  },
}
