import { API_BASE_URL, ApiError, apiFetch } from './api'
import type {
  AnalyticsSummaryOut,
  CompletionTrendPoint,
  DailyActivityPoint,
} from '../types/analytics'

export const analyticsService = {
  getSummary(token: string | null, subjectId?: string): Promise<AnalyticsSummaryOut> {
    const qs = subjectId ? `?subject_id=${encodeURIComponent(subjectId)}` : ''
    return apiFetch<AnalyticsSummaryOut>(`/analytics/summary${qs}`, token)
  },

  getWeeklyActivity(token: string | null, days = 14): Promise<DailyActivityPoint[]> {
    return apiFetch<DailyActivityPoint[]>(`/analytics/weekly-activity?days=${days}`, token)
  },

  getCompletionTrend(token: string | null, days = 30): Promise<CompletionTrendPoint[]> {
    return apiFetch<CompletionTrendPoint[]>(`/analytics/completion-trend?days=${days}`, token)
  },

  async exportReport(format: 'csv' | 'pdf', token: string | null): Promise<void> {
    const headers = new Headers()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }

    const res = await fetch(`${API_BASE_URL}/analytics/export?format=${format}`, {
      method: 'GET',
      headers,
    })

    if (!res.ok) {
      let message = res.statusText || `Export failed (${res.status})`
      try {
        const body = (await res.json()) as Record<string, unknown>
        if (typeof body.detail === 'string' && body.detail.trim()) {
          message = body.detail
        }
      } catch {
        // Ignore JSON parse failure
      }
      throw new ApiError(message, res.status)
    }

    const blob = await res.blob()
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `syllabusflow_report.${format}`
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.URL.revokeObjectURL(url)
  },
}
