export type DocumentProcessingStatus =
  | 'uploaded'
  | 'queued'
  | 'converting'
  | 'extracting_text'
  | 'ai_parsing'
  | 'reconciling'
  | 'auditing'
  | 'ready_for_review'
  | 'confirmed'
  | 'text_extracted'
  | 'not_syllabus'
  | 'failed'
  | string

export interface SyllabusDocument {
  id: string
  semester_id?: string | null
  original_filename: string
  content_type?: string
  file_type?: string
  file_size_bytes: number
  processing_status: DocumentProcessingStatus
  last_completed_stage: string | null
  error_message: string | null
  is_ocr_used: boolean
  page_count: number | null
  created_at: string
  updated_at: string
}

export interface JobSummary {
  id: string
  status: string
  attempt_count: number
  max_attempts: number
  next_retry_at: string | null
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface DocumentUploadResponse {
  document: SyllabusDocument
  job: JobSummary
}

export interface DocumentStatusResponse {
  document_id: string
  processing_status: DocumentProcessingStatus
  last_completed_stage: string | null
  page_count: number | null
  is_ocr_used: boolean
  error_message: string | null
  latest_job: JobSummary | null
}

export interface PreviewUrlResponse {
  document_id: string
  signed_url: string
  expires_in: number
}
