import { apiFetch } from './api'
import type {
  CloneSyllabusOut,
  ShareLinkOut,
  SharedSyllabusOut,
} from '../types/sharing'

export const sharingService = {
  createShareLink(subjectId: string, token: string | null): Promise<ShareLinkOut> {
    return apiFetch<ShareLinkOut>(`/subjects/${subjectId}/share`, token, {
      method: 'POST',
    })
  },

  revokeShareLink(
    subjectId: string,
    token: string | null,
  ): Promise<{ revoked: boolean; subject_id: string }> {
    return apiFetch<{ revoked: boolean; subject_id: string }>(
      `/subjects/${subjectId}/share`,
      token,
      { method: 'DELETE' },
    )
  },

  getSharedSyllabus(shareToken: string): Promise<SharedSyllabusOut> {
    return apiFetch<SharedSyllabusOut>(`/share/${shareToken}`, null)
  },

  cloneSharedSyllabus(
    shareToken: string,
    token: string | null,
  ): Promise<CloneSyllabusOut> {
    return apiFetch<CloneSyllabusOut>(`/share/${shareToken}/clone`, token, {
      method: 'POST',
    })
  },
}
