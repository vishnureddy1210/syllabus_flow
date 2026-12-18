import { apiFetch } from './api'
import type {
  OverallProgressOut,
  SearchResultOut,
  SearchTopicsParams,
  SubjectProgressOut,
  TopicHistoryOut,
  TopicNoteOut,
  TopicStatus,
  TopicStatusResponse,
  TopicTrackingOut,
  TopicTrackingUpdatePayload,
  UnitProgressOut,
} from '../types/progress'
import type { SubjectTreeOut } from '../types/syllabus'

export const progressService = {
  getOverallProgress(token: string | null): Promise<OverallProgressOut> {
    return apiFetch<OverallProgressOut>('/progress/overview', token)
  },

  getSubjectProgress(token: string | null): Promise<SubjectProgressOut[]> {
    return apiFetch<SubjectProgressOut[]>('/progress/subjects', token)
  },

  getUnitProgress(subjectId: string, token: string | null): Promise<UnitProgressOut[]> {
    return apiFetch<UnitProgressOut[]>(`/progress/units/${subjectId}`, token)
  },

  getSubjectTree(subjectId: string, token: string | null): Promise<SubjectTreeOut> {
    return apiFetch<SubjectTreeOut>(`/subjects/${subjectId}/tree`, token)
  },

  updateTopicStatus(
    topicId: string,
    status: TopicStatus,
    token: string | null,
  ): Promise<TopicStatusResponse> {
    return apiFetch<TopicStatusResponse>(`/topics/${topicId}/status`, token, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    })
  },

  updateTopicTracking(
    topicId: string,
    data: TopicTrackingUpdatePayload,
    token: string | null,
  ): Promise<TopicTrackingOut> {
    return apiFetch<TopicTrackingOut>(`/topics/${topicId}/tracking`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  getTopicNote(topicId: string, token: string | null): Promise<TopicNoteOut | null> {
    return apiFetch<TopicNoteOut | null>(`/topics/${topicId}/notes`, token)
  },

  saveTopicNote(
    topicId: string,
    content: string,
    token: string | null,
  ): Promise<TopicNoteOut> {
    return apiFetch<TopicNoteOut>(`/topics/${topicId}/notes`, token, {
      method: 'PUT',
      body: JSON.stringify({ content }),
    })
  },

  getTopicHistory(topicId: string, token: string | null): Promise<TopicHistoryOut[]> {
    return apiFetch<TopicHistoryOut[]>(`/topics/${topicId}/history`, token)
  },

  searchTopics(params: SearchTopicsParams, token: string | null): Promise<SearchResultOut> {
    const qs = new URLSearchParams()
    if (params.q && params.q.trim()) qs.set('q', params.q.trim())
    if (params.subject_id) qs.set('subject_id', params.subject_id)
    if (params.unit_id) qs.set('unit_id', params.unit_id)
    if (params.status) qs.set('status', params.status)
    if (params.priority) qs.set('priority', params.priority)
    if (params.difficulty) qs.set('difficulty', params.difficulty)
    if (params.needs_revision_only) qs.set('needs_revision_only', 'true')
    if (params.sort) qs.set('sort', params.sort)
    if (params.limit !== undefined) qs.set('limit', String(params.limit))
    if (params.offset !== undefined) qs.set('offset', String(params.offset))
    const queryStr = qs.toString()
    return apiFetch<SearchResultOut>(`/search${queryStr ? `?${queryStr}` : ''}`, token)
  },

  generateTopicAssist(
    topicId: string,
    mode: 'cheatsheet' | 'quiz',
    token: string | null,
  ): Promise<{
    topic_id: string
    mode: 'cheatsheet' | 'quiz'
    cheatsheet_markdown: string | null
    questions:
      | {
          question: string
          options: string[]
          correct_index: number
          explanation: string
        }[]
      | null
  }> {
    return apiFetch(`/topics/${topicId}/ai-assist`, token, {
      method: 'POST',
      body: JSON.stringify({ mode }),
    })
  },
}
