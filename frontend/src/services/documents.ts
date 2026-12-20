import { API_BASE_URL, ApiError, apiFetch } from './api'
import type {
  DocumentStatusResponse,
  DocumentUploadResponse,
  PreviewUrlResponse,
  SyllabusDocument,
} from '../types/document'

function parseXhrError(responseText: string, status: number, statusText: string): string {
  try {
    const parsed = JSON.parse(responseText) as Record<string, unknown>
    if (typeof parsed.detail === 'string' && parsed.detail.trim()) {
      return parsed.detail
    }
    if (Array.isArray(parsed.detail) && parsed.detail.length > 0) {
      const first = parsed.detail[0] as Record<string, unknown> | undefined
      if (first && typeof first.msg === 'string') {
        return first.msg
      }
    }
    if (typeof parsed.message === 'string' && parsed.message.trim()) {
      return parsed.message
    }
  } catch {
    // Ignore JSON parse errors on non-JSON error bodies
  }
  if (status === 429) {
    return "You've reached the hourly limit for this action. Please wait a few minutes and try again."
  }
  return statusText || `Upload failed (${status})`
}

export const documentsService = {
  uploadDocument(
    file: File,
    token: string | null,
    onProgress?: (percent: number) => void,
  ): Promise<DocumentUploadResponse> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${API_BASE_URL}/documents/upload`)

      if (token) {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`)
      }

      xhr.upload.onprogress = (event: ProgressEvent) => {
        if (event.lengthComputable && onProgress) {
          const percent = Math.min(100, Math.round((event.loaded / event.total) * 100))
          onProgress(percent)
        }
      }

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            const data = JSON.parse(xhr.responseText) as DocumentUploadResponse
            resolve(data)
          } catch {
            reject(new ApiError('Invalid JSON response from server', xhr.status))
          }
          return
        }
        const message = parseXhrError(xhr.responseText, xhr.status, xhr.statusText)
        reject(new ApiError(message, xhr.status))
      }

      xhr.onerror = () => {
        reject(new ApiError('Network error while uploading document', 0))
      }

      xhr.onabort = () => {
        reject(new ApiError('Upload was aborted', 0))
      }

      const formData = new FormData()
      formData.append('file', file)
      xhr.send(formData)
    })
  },

  listDocuments(token: string | null): Promise<SyllabusDocument[]> {
    return apiFetch<SyllabusDocument[]>('/documents', token)
  },

  getDocumentStatus(id: string, token: string | null): Promise<DocumentStatusResponse> {
    return apiFetch<DocumentStatusResponse>(`/documents/${id}/status`, token)
  },

  getPreviewUrl(id: string, token: string | null): Promise<PreviewUrlResponse> {
    return apiFetch<PreviewUrlResponse>(`/documents/${id}/preview-url`, token)
  },

  retryDocument(id: string, token: string | null): Promise<DocumentStatusResponse> {
    return apiFetch<DocumentStatusResponse>(`/documents/${id}/retry`, token, {
      method: 'POST',
    })
  },

  deleteDocument(
    id: string,
    token: string | null,
    deleteSubjects = false,
  ): Promise<{ deleted: boolean; document_id: string; deleted_subjects_count?: number }> {
    return apiFetch<{ deleted: boolean; document_id: string; deleted_subjects_count?: number }>(
      `/documents/${id}?delete_subjects=${deleteSubjects}`,
      token,
      {
        method: 'DELETE',
      },
    )
  },
}
