import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
} from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from "@clerk/react"
import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  ExternalLink,
  Eye,
  FileText,
  Loader2,
  RotateCcw,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../components/ui/dialog'
import { ColdStartNotice } from '../components/ui/ColdStartNotice'
import { Skeleton } from '../components/ui/skeleton'
import { getCached, invalidateCache, setCached } from '../lib/swrCache'
import { ApiError } from '../services/api'
import { documentsService } from '../services/documents'
import type { DocumentProcessingStatus, SyllabusDocument } from '../types/document'

const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.doc', '.png', '.jpg', '.jpeg']
const MAX_UPLOAD_BYTES = 25 * 1024 * 1024
const ACTIVE_STATUSES = new Set<DocumentProcessingStatus>([
  'uploaded',
  'queued',
  'converting',
  'extracting_text',
  'ai_parsing',
  'reconciling',
  'auditing',
])

interface BannerState {
  type: 'success' | 'error' | 'warning'
  message: string
}

interface PreviewModalState {
  document: SyllabusDocument
  signedUrl: string
}

function getFileExtension(filename: string): string {
  const idx = filename.lastIndexOf('.')
  return idx >= 0 ? filename.slice(idx).toLowerCase() : ''
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function getStatusBadge(status: DocumentProcessingStatus): {
  label: string
  variant: 'secondary' | 'warning' | 'info' | 'success' | 'destructive'
} {
  switch (status) {
    case 'uploaded':
      return { label: 'Uploaded', variant: 'secondary' }
    case 'queued':
      return { label: 'Queued', variant: 'warning' }
    case 'converting':
      return { label: 'Converting', variant: 'info' }
    case 'extracting_text':
      return { label: 'Extracting Text', variant: 'info' }
    case 'ai_parsing':
      return { label: 'AI Parsing', variant: 'info' }
    case 'reconciling':
      return { label: 'Reconciling', variant: 'info' }
    case 'auditing':
      return { label: 'Auditing', variant: 'info' }
    case 'ready_for_review':
      return { label: 'Ready for Review', variant: 'info' }
    case 'confirmed':
      return { label: 'Confirmed', variant: 'success' }
    case 'text_extracted':
      return { label: 'Text Extracted', variant: 'success' }
    case 'not_syllabus':
      return { label: 'Not a Syllabus', variant: 'warning' }
    case 'failed':
      return { label: 'Failed', variant: 'destructive' }
    default:
      return { label: status, variant: 'secondary' }
  }
}

function getExtractionStageProgress(
  status: DocumentProcessingStatus,
): { step: number; total: number; label: string; percent: number } {
  switch (status) {
    case 'uploaded':
      return { step: 1, total: 4, label: 'Uploading', percent: 15 }
    case 'queued':
      return { step: 1, total: 4, label: 'Queued — waiting to start', percent: 25 }
    case 'converting':
    case 'extracting_text':
      return { step: 2, total: 4, label: 'Reading document', percent: 45 }
    case 'ai_parsing':
      return { step: 3, total: 4, label: 'Extracting topics with AI', percent: 70 }
    case 'reconciling':
    case 'auditing':
      return { step: 4, total: 4, label: 'Finalizing', percent: 90 }
    default:
      return { step: 1, total: 4, label: 'Processing', percent: 30 }
  }
}

function getPreviewKind(doc: SyllabusDocument): 'pdf' | 'image' | 'other' {
  const ext = getFileExtension(doc.original_filename)
  if (doc.content_type === 'application/pdf' || ext === '.pdf') return 'pdf'
  if (
    doc.content_type === 'image/png' ||
    doc.content_type === 'image/jpeg' ||
    ext === '.png' ||
    ext === '.jpg' ||
    ext === '.jpeg'
  ) {
    return 'image'
  }
  return 'other'
}

export function DocumentsPage() {
  const { getToken } = useAuth()
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const initialDocs = getCached<SyllabusDocument[]>('documents:list')
  const [documents, setDocuments] = useState<SyllabusDocument[]>(initialDocs ?? [])
  const [loading, setLoading] = useState(!initialDocs)
  const [fetchError, setFetchError] = useState<string | null>(null)

  const [isDragging, setIsDragging] = useState(false)
  const [validationError, setValidationError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)

  const [banner, setBanner] = useState<BannerState | null>(null)
  const [busyDocId, setBusyDocId] = useState<string | null>(null)
  const [previewModal, setPreviewModal] = useState<PreviewModalState | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<SyllabusDocument | null>(null)
  const [deleteSubjects, setDeleteSubjects] = useState(false)

  const loadDocuments = useCallback(async () => {
    const cached = getCached<SyllabusDocument[]>('documents:list')
    if (!cached) {
      setLoading(true)
    }
    setFetchError(null)
    try {
      const token = await getToken()
      const items = await documentsService.listDocuments(token)
      setDocuments(items)
      setCached('documents:list', items)
    } catch (err) {
      if (!cached) {
        setFetchError(err instanceof Error ? err.message : 'Failed to load documents')
      }
    } finally {
      setLoading(false)
    }
  }, [getToken])

  useEffect(() => {
    void loadDocuments()
  }, [loadDocuments])

  const activeDocIds = useMemo(
    () =>
      documents
        .filter((doc) => ACTIVE_STATUSES.has(doc.processing_status))
        .map((doc) => doc.id),
    [documents],
  )

  useEffect(() => {
    if (activeDocIds.length === 0) return

    let cancelled = false
    const poll = async () => {
      try {
        const token = await getToken()
        const updates = await Promise.all(
          activeDocIds.map(async (id) => {
            try {
              return await documentsService.getDocumentStatus(id, token)
            } catch {
              return null
            }
          }),
        )
        if (cancelled) return

        const updateMap = new Map(
          updates
            .filter((u): u is NonNullable<typeof u> => u !== null)
            .map((u) => [u.document_id, u]),
        )
        if (updateMap.size === 0) return

        setDocuments((prev) =>
          prev.map((doc) => {
            const next = updateMap.get(doc.id)
            if (!next) return doc
            return {
              ...doc,
              processing_status: next.processing_status,
              last_completed_stage: next.last_completed_stage,
              page_count: next.page_count,
              is_ocr_used: next.is_ocr_used,
              error_message: next.error_message,
            }
          }),
        )
      } catch {
        // Ignore transient polling failures
      }
    }

    const timer = window.setInterval(() => {
      void poll()
    }, 3000)

    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [activeDocIds, getToken])

  const validateAndUpload = async (file: File) => {
    if (uploading) return

    setValidationError(null)
    setBanner(null)

    const ext = getFileExtension(file.name)
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      setValidationError(
        `Unsupported file type "${ext || 'unknown'}". Allowed: ${ALLOWED_EXTENSIONS.join(', ')}.`,
      )
      return
    }

    if (file.size === 0) {
      setValidationError('Selected file is empty (0 bytes).')
      return
    }

    if (file.size > MAX_UPLOAD_BYTES) {
      setValidationError('File exceeds the maximum allowed size of 25 MB.')
      return
    }

    setUploading(true)
    setUploadProgress(0)

    try {
      const token = await getToken()
      const res = await documentsService.uploadDocument(file, token, (percent) => {
        setUploadProgress(percent)
      })
      setDocuments((prev) => [res.document, ...prev])
      invalidateCache('documents:')
      setBanner({
        type: 'success',
        message: `"${res.document.original_filename}" uploaded and queued for processing.`,
      })
    } catch (err) {
      setBanner({
        type: err instanceof ApiError && err.status === 429 ? 'warning' : 'error',
        message: err instanceof Error ? err.message : 'Failed to upload document',
      })
    } finally {
      setUploading(false)
      setUploadProgress(0)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
    }
  }

  const handleFileInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (file) void validateAndUpload(file)
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setIsDragging(false)
    if (uploading) return
    const file = event.dataTransfer.files?.[0]
    if (file) void validateAndUpload(file)
  }

  const handlePreview = async (doc: SyllabusDocument) => {
    setBusyDocId(doc.id)
    setBanner(null)
    try {
      const token = await getToken()
      const res = await documentsService.getPreviewUrl(doc.id, token)
      setPreviewModal({ document: doc, signedUrl: res.signed_url })
    } catch (err) {
      setBanner({
        type: 'error',
        message: err instanceof Error ? err.message : 'Unable to load preview URL',
      })
    } finally {
      setBusyDocId(null)
    }
  }

  const handleRetry = async (doc: SyllabusDocument) => {
    setBusyDocId(doc.id)
    setBanner(null)
    try {
      const token = await getToken()
      const statusRes = await documentsService.retryDocument(doc.id, token)
      setDocuments((prev) =>
        prev.map((item) =>
          item.id === doc.id
            ? {
                ...item,
                processing_status: statusRes.processing_status,
                last_completed_stage: statusRes.last_completed_stage,
                page_count: statusRes.page_count,
                is_ocr_used: statusRes.is_ocr_used,
                error_message: statusRes.error_message,
              }
            : item,
        ),
      )
      invalidateCache('documents:')
      setBanner({
        type: 'success',
        message: `Re-queued "${doc.original_filename}" for processing.`,
      })
    } catch (err) {
      setBanner({
        type: err instanceof ApiError && err.status === 429 ? 'warning' : 'error',
        message: err instanceof Error ? err.message : 'Failed to retry document',
      })
    } finally {
      setBusyDocId(null)
    }
  }

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return
    const target = deleteTarget
    setBusyDocId(target.id)
    setBanner(null)
    try {
      const token = await getToken()
      const res = await documentsService.deleteDocument(target.id, token, deleteSubjects)
      setDocuments((prev) => prev.filter((item) => item.id !== target.id))
      invalidateCache('documents:', 'dashboard:', 'progress:', 'analytics:', 'planner:')
      setDeleteTarget(null)
      setDeleteSubjects(false)
      setBanner({
        type: 'success',
        message:
          deleteSubjects && (res.deleted_subjects_count ?? 0) > 0
            ? `Deleted "${target.original_filename}" and ${res.deleted_subjects_count} imported subject${res.deleted_subjects_count === 1 ? '' : 's'}.`
            : `Deleted "${target.original_filename}".`,
      })
    } catch (err) {
      setBanner({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to delete document',
      })
    } finally {
      setBusyDocId(null)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
            Documents
          </h1>
          <p className="mt-0.5 text-sm text-[#64748B] dark:text-slate-400">
            Upload course syllabi (PDF, DOCX, DOC, PNG, JPEG) for AI extraction and review.
          </p>
        </div>

        <Button disabled={uploading} onClick={() => fileInputRef.current?.click()} size="sm">
          <Upload className="h-4 w-4" strokeWidth={1.75} />
          {uploading ? `Uploading ${uploadProgress}%` : 'Upload Syllabus'}
        </Button>
      </div>

      {banner && (
        <div
          role="status"
          className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs font-medium ${
            banner.type === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200'
              : banner.type === 'warning'
                ? 'border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200'
                : 'border-red-200 bg-red-50 text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200'
          }`}
        >
          <div className="flex items-center gap-2">
            {banner.type === 'success' ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            ) : (
              <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            )}
            <span>{banner.message}</span>
          </div>
          <button type="button" onClick={() => setBanner(null)} aria-label="Dismiss">
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>
      )}

      {/* Dropzone */}
      <Card
        role="button"
        tabIndex={uploading ? -1 : 0}
        onClick={() => {
          if (!uploading) fileInputRef.current?.click()
        }}
        onKeyDown={(e) => {
          if (!uploading && (e.key === 'Enter' || e.key === ' ')) {
            e.preventDefault()
            fileInputRef.current?.click()
          }
        }}
        onDragOver={(e) => {
          e.preventDefault()
          if (!uploading) setIsDragging(true)
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`cursor-pointer border-dashed transition-colors ${
          isDragging
            ? 'border-[#0F172A] bg-[#F1F5F9]/60 dark:border-slate-400 dark:bg-slate-800/40'
            : ''
        } ${uploading ? 'cursor-default opacity-75' : 'hover:border-slate-400'}`}
      >
        <CardContent className="p-6 text-center sm:p-8">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.doc,image/*"
            onChange={handleFileInputChange}
            disabled={uploading}
            className="hidden"
          />

          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg border border-[#E2E8F0] bg-[#F1F5F9] text-[#0F172A] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100">
            {uploading ? (
              <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
            ) : (
              <Upload className="h-4 w-4" strokeWidth={1.75} />
            )}
          </div>

          <h2 className="mt-3 text-sm font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
            {uploading ? 'Uploading document...' : 'Drag and drop your syllabus here'}
          </h2>
          <p className="mt-1 text-xs text-[#64748B] dark:text-slate-400">
            PDF, DOCX, DOC, PNG, JPG, JPEG · Max 25 MB
          </p>

          <div className="mt-4">
            <Button
              variant="outline"
              size="sm"
              disabled={uploading}
              onClick={(e) => {
                e.stopPropagation()
                fileInputRef.current?.click()
              }}
            >
              {uploading ? `Uploading (${uploadProgress}%)` : 'Select File'}
            </Button>
          </div>

          {uploading && (
            <div className="mx-auto mt-5 max-w-md">
              <div className="mb-1 flex justify-between text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                <span>Uploading to private storage</span>
                <span>{uploadProgress}%</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#F1F5F9] dark:bg-slate-800">
                <div
                  className="h-full bg-[#0F172A] transition-all duration-150 dark:bg-slate-100"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}

          {validationError && (
            <p className="mt-4 text-xs font-medium text-red-600 dark:text-red-400" role="alert">
              {validationError}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Documents List */}
      <Card>
        <CardHeader className="border-b border-[#E2E8F0] py-3.5 dark:border-slate-800">
          <CardTitle>Uploaded Documents</CardTitle>
        </CardHeader>

        {loading ? (
          <div className="divide-y divide-[#E2E8F0] dark:divide-slate-800" aria-busy="true">
            {[1, 2, 3].map((item) => (
              <div key={item} className="flex items-center justify-between gap-4 px-5 py-4">
                <div className="space-y-2">
                  <Skeleton className="h-4 w-52" />
                  <Skeleton className="h-3 w-36" />
                </div>
                <Skeleton className="h-6 w-24 rounded-md" />
              </div>
            ))}
            <div className="px-5 py-2">
              <ColdStartNotice active={loading} />
            </div>
          </div>
        ) : fetchError ? (
          <div className="p-5">
            <div className="flex flex-col justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-800 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200 sm:flex-row sm:items-center">
              <div className="flex items-center gap-2">
                <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
                <span>{fetchError}</span>
              </div>
              <Button variant="outline" size="sm" onClick={() => void loadDocuments()}>
                <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
                Retry
              </Button>
            </div>
          </div>
        ) : documents.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <FileText className="mx-auto h-8 w-8 text-[#64748B]" strokeWidth={1.75} />
            <p className="mt-3 text-sm font-medium text-[#0F172A] dark:text-slate-100">
              No documents uploaded yet
            </p>
            <p className="mt-1 text-xs text-[#64748B] dark:text-slate-400">
              Upload your first syllabus file above to begin extraction.
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-[#E2E8F0] dark:divide-slate-800">
            {documents.map((doc) => {
              const badge = getStatusBadge(doc.processing_status)
              const isActive = ACTIVE_STATUSES.has(doc.processing_status)
              const isBusy = busyDocId === doc.id

              return (
                <li
                  key={doc.id}
                  className="px-5 py-3.5 transition-colors hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                >
                  <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <FileText className="h-4 w-4 shrink-0 text-[#64748B]" strokeWidth={1.75} />
                        <span className="truncate text-sm font-medium text-[#0F172A] dark:text-slate-100">
                          {doc.original_filename}
                        </span>
                        <Badge variant={badge.variant}>
                          {isActive && <Loader2 className="h-3 w-3 animate-spin" strokeWidth={1.75} />}
                          {badge.label}
                        </Badge>
                        {doc.is_ocr_used && <Badge variant="outline">OCR</Badge>}
                      </div>

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                        <span>{formatBytes(doc.file_size_bytes)}</span>
                        {doc.page_count !== null && (
                          <span>
                            {doc.page_count} {doc.page_count === 1 ? 'page' : 'pages'}
                          </span>
                        )}
                        <span>Uploaded {formatTimestamp(doc.created_at)}</span>
                      </div>

                      {isActive && (() => {
                        const stage = getExtractionStageProgress(doc.processing_status)
                        return (
                          <div className="mt-2 max-w-md space-y-1.5">
                            <div className="flex items-center justify-between gap-2 text-[11px] text-[#64748B] dark:text-slate-400">
                              <span className="inline-flex items-center gap-1.5 font-medium text-[#0F172A] dark:text-slate-200">
                                <span className="relative flex h-2 w-2">
                                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-indigo-400 opacity-75" />
                                  <span className="relative inline-flex h-2 w-2 rounded-full bg-indigo-500" />
                                </span>
                                {stage.label}
                              </span>
                              <span className="tabular-nums">
                                Step {stage.step}/{stage.total}
                              </span>
                            </div>
                            <div className="relative h-1.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                              <div
                                className="h-full rounded-full bg-[#0F172A] transition-[width] duration-500 ease-out dark:bg-slate-100"
                                style={{ width: `${stage.percent}%` }}
                              />
                              <div className="sf-indeterminate-bar absolute inset-y-0 left-0 w-1/3 rounded-full bg-white/30 dark:bg-slate-900/30" />
                            </div>
                          </div>
                        )
                      })()}

                      {doc.processing_status === 'failed' && doc.error_message && (
                        <div className="mt-2 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200">
                          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
                          <span className="break-words">{doc.error_message}</span>
                        </div>
                      )}

                      {doc.processing_status === 'not_syllabus' && doc.error_message && (
                        <div className="mt-2 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-amber-400" strokeWidth={1.75} />
                          <span className="break-words">{doc.error_message}</span>
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap shrink-0 items-center gap-2">
                      {doc.processing_status === 'ready_for_review' && (
                        <Link to={`/documents/${doc.id}/review`}>
                          <Button size="sm">
                            <ClipboardCheck className="h-3.5 w-3.5" strokeWidth={1.75} />
                            Review Syllabus
                          </Button>
                        </Link>
                      )}

                      {doc.processing_status === 'confirmed' && (
                        <Link to={`/documents/${doc.id}/review`}>
                          <Button variant="outline" size="sm">
                            <ClipboardCheck className="h-3.5 w-3.5" strokeWidth={1.75} />
                            View / Edit
                          </Button>
                        </Link>
                      )}

                      <Button
                        variant="outline"
                        size="sm"
                        disabled={isBusy}
                        onClick={() => void handlePreview(doc)}
                      >
                        <Eye className="h-3.5 w-3.5" strokeWidth={1.75} />
                        Preview
                      </Button>

                      {doc.processing_status === 'not_syllabus' && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={uploading || isBusy}
                          onClick={(e) => {
                e.stopPropagation()
                fileInputRef.current?.click()
              }}
                        >
                          <Upload className="h-3.5 w-3.5" strokeWidth={1.75} />
                          Upload Another
                        </Button>
                      )}

                      {doc.processing_status === 'failed' && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={isBusy}
                          onClick={() => void handleRetry(doc)}
                          className="min-w-[74px]"
                        >
                          {isBusy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                          ) : (
                            <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
                          )}
                          Retry
                        </Button>
                      )}

                      <Button
                        variant="ghost"
                        size="icon"
                        disabled={isBusy}
                        onClick={() => {
                          setDeleteSubjects(false)
                          setDeleteTarget(doc)
                        }}
                        aria-label={`Delete ${doc.original_filename}`}
                        className="text-[#64748B] hover:text-red-600 dark:hover:text-red-400"
                      >
                        {isBusy ? (
                          <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
                        ) : (
                          <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                        )}
                      </Button>
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </Card>

      {/* Preview Dialog */}
      <Dialog open={previewModal !== null} onOpenChange={(open) => !open && setPreviewModal(null)}>
        <DialogContent className="max-w-4xl p-0 overflow-hidden">
          <DialogHeader className="border-b border-[#E2E8F0] px-5 py-3.5 dark:border-slate-800">
            <DialogTitle className="truncate">{previewModal?.document.original_filename}</DialogTitle>
          </DialogHeader>
          {previewModal && (
            <div className="bg-[#FAFAFA] p-4 dark:bg-slate-950">
              {getPreviewKind(previewModal.document) === 'pdf' && (
                <iframe
                  src={previewModal.signedUrl}
                  title={previewModal.document.original_filename}
                  className="h-[70vh] w-full rounded-lg border border-[#E2E8F0] bg-white dark:border-slate-800"
                />
              )}
              {getPreviewKind(previewModal.document) === 'image' && (
                <div className="flex justify-center">
                  <img
                    src={previewModal.signedUrl}
                    alt={previewModal.document.original_filename}
                    className="max-h-[70vh] rounded-lg border border-[#E2E8F0] object-contain dark:border-slate-800"
                  />
                </div>
              )}
              {getPreviewKind(previewModal.document) === 'other' && (
                <div className="py-12 text-center">
                  <FileText className="mx-auto h-8 w-8 text-[#64748B]" strokeWidth={1.75} />
                  <p className="mt-3 text-sm font-medium text-[#0F172A] dark:text-slate-100">
                    Inline preview is not available for Word documents
                  </p>
                  <a
                    href={previewModal.signedUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-4 inline-flex"
                  >
                    <Button size="sm">
                      <ExternalLink className="h-4 w-4" strokeWidth={1.75} />
                      Open / Download Original
                    </Button>
                  </a>
                </div>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Delete Confirmation Dialog */}
      <Dialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteTarget(null)
            setDeleteSubjects(false)
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete document?</DialogTitle>
            <DialogDescription>
              This permanently deletes{' '}
              <span className="font-medium text-[#0F172A] dark:text-slate-100">
                {deleteTarget?.original_filename}
              </span>{' '}
              and all extracted artifacts from private storage.
            </DialogDescription>
          </DialogHeader>
          <label className="mt-4 flex cursor-pointer items-center gap-2.5 rounded-lg border border-[#E2E8F0] bg-[#FAFAFA] px-3 py-2.5 text-xs text-[#0F172A] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200">
            <input
              type="checkbox"
              checked={deleteSubjects}
              onChange={(e) => setDeleteSubjects(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-[#0F172A] focus:ring-[#0F172A]"
            />
            <span>Also delete subjects imported from this document</span>
          </label>
          <DialogFooter>
            <Button
              variant="outline"
              disabled={busyDocId === deleteTarget?.id}
              onClick={() => {
                setDeleteTarget(null)
                setDeleteSubjects(false)
              }}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={busyDocId === deleteTarget?.id}
              onClick={() => void handleConfirmDelete()}
            >
              {busyDocId === deleteTarget?.id && (
                <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
              )}
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
