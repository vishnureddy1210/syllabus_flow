import { apiFetch } from './api'
import type {
  ChapterTreeOut,
  ChapterUpdatePayload,
  SubjectTreeOut,
  SubjectUpdatePayload,
  SyllabusDraftOut,
  TopicCreatePayload,
  TopicMovePayload,
  TopicReorderPayload,
  TopicTreeOut,
  TopicUpdatePayload,
  UnitTreeOut,
  UnitUpdatePayload,
} from '../types/syllabus'

export const syllabusService = {
  getDraft(
    documentId: string,
    token: string | null,
    includeDeleted = true,
  ): Promise<SyllabusDraftOut> {
    return apiFetch<SyllabusDraftOut>(
      `/syllabus/${documentId}/draft?include_deleted=${includeDeleted}`,
      token,
    )
  },

  confirmSyllabus(
    documentId: string,
    token: string | null,
  ): Promise<{ document_id: string; processing_status: string }> {
    return apiFetch<{ document_id: string; processing_status: string }>(
      `/syllabus/${documentId}/confirm`,
      token,
      { method: 'POST' },
    )
  },

  updateSubject(
    id: string,
    data: SubjectUpdatePayload,
    token: string | null,
  ): Promise<SubjectTreeOut> {
    return apiFetch<SubjectTreeOut>(`/subjects/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  deleteSubject(
    id: string,
    token: string | null,
  ): Promise<{ deleted: boolean; subject_id: string }> {
    return apiFetch<{ deleted: boolean; subject_id: string }>(`/subjects/${id}`, token, {
      method: 'DELETE',
    })
  },

  updateUnit(
    id: string,
    data: UnitUpdatePayload,
    token: string | null,
  ): Promise<UnitTreeOut> {
    return apiFetch<UnitTreeOut>(`/units/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  updateChapter(
    id: string,
    data: ChapterUpdatePayload,
    token: string | null,
  ): Promise<ChapterTreeOut> {
    return apiFetch<ChapterTreeOut>(`/chapters/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  createTopic(data: TopicCreatePayload, token: string | null): Promise<TopicTreeOut> {
    return apiFetch<TopicTreeOut>('/topics', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  updateTopic(
    id: string,
    data: TopicUpdatePayload,
    token: string | null,
  ): Promise<TopicTreeOut> {
    return apiFetch<TopicTreeOut>(`/topics/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  deleteTopic(
    id: string,
    token: string | null,
  ): Promise<{ deleted_count: number; deleted_batch_id: string }> {
    return apiFetch<{ deleted_count: number; deleted_batch_id: string }>(
      `/topics/${id}`,
      token,
      { method: 'DELETE' },
    )
  },

  restoreTopic(
    id: string,
    token: string | null,
  ): Promise<{ restored_count: number; topic_id: string }> {
    return apiFetch<{ restored_count: number; topic_id: string }>(
      `/topics/${id}/restore`,
      token,
      { method: 'POST' },
    )
  },

  reorderTopics(
    data: TopicReorderPayload,
    token: string | null,
  ): Promise<TopicTreeOut[]> {
    return apiFetch<TopicTreeOut[]>('/topics/reorder', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  moveTopic(
    id: string,
    data: TopicMovePayload,
    token: string | null,
  ): Promise<TopicTreeOut> {
    return apiFetch<TopicTreeOut>(`/topics/${id}/move`, token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },
}
