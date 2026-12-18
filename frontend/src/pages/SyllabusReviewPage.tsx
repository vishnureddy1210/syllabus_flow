import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type DragEvent,
} from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '@clerk/clerk-react'
import {
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  ArrowRightLeft,
  ArrowUp,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  FileText,
  GripVertical,
  Loader2,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../components/ui/dialog'
import { Input, Select } from '../components/ui/input'
import { documentsService } from '../services/documents'
import { syllabusService } from '../services/syllabus'
import type {
  ChapterTreeOut,
  SubjectTreeOut,
  SyllabusDraftOut,
  TopicItemType,
  TopicTreeOut,
  UnitTreeOut,
} from '../types/syllabus'

interface BannerState {
  type: 'success' | 'error'
  message: string
}

interface AddTopicTarget {
  subjectId: string
  unitId: string
  chapterId: string | null
  parentTopicId: string | null
  label: string
}

interface MoveModalState {
  topic: TopicTreeOut
}

function getPreviewKind(filename: string): 'pdf' | 'image' | 'other' {
  const lower = filename.toLowerCase()
  if (lower.endsWith('.pdf')) return 'pdf'
  if (lower.endsWith('.png') || lower.endsWith('.jpg') || lower.endsWith('.jpeg')) {
    return 'image'
  }
  return 'other'
}

function collectAllCollapsibleIds(subjects: SubjectTreeOut[]): string[] {
  const ids: string[] = []
  const walkTopics = (topics: TopicTreeOut[]) => {
    for (const t of topics) {
      if (t.subtopics.length > 0) {
        ids.push(`topic:${t.id}`)
        walkTopics(t.subtopics)
      }
    }
  }
  for (const s of subjects) {
    ids.push(`subject:${s.id}`)
    for (const u of s.units) {
      ids.push(`unit:${u.id}`)
      walkTopics(u.topics)
      for (const c of u.chapters) {
        ids.push(`chapter:${c.id}`)
        walkTopics(c.topics)
      }
    }
  }
  return ids
}

function filterTopicList(
  topics: TopicTreeOut[],
  query: string,
  showDeleted: boolean,
): TopicTreeOut[] {
  const q = query.trim().toLowerCase()
  const out: TopicTreeOut[] = []
  for (const t of topics) {
    if (!showDeleted && t.is_deleted) continue
    const filteredSubs = filterTopicList(t.subtopics, query, showDeleted)
    const selfMatches =
      !q ||
      t.title.toLowerCase().includes(q) ||
      (t.original_numbering ?? '').toLowerCase().includes(q)
    if (selfMatches || filteredSubs.length > 0) {
      out.push({ ...t, subtopics: filteredSubs })
    }
  }
  return out
}

interface InlineTitleProps {
  value: string
  disabled?: boolean
  className?: string
  onSave: (nextValue: string) => Promise<void>
}

function InlineTitle({ value, disabled, className = '', onSave }: InlineTitleProps) {
  const [editing, setEditing] = useState(false)
  const [draftValue, setDraftValue] = useState(value)

  useEffect(() => {
    setDraftValue(value)
  }, [value])

  const commit = async () => {
    const trimmed = draftValue.trim()
    setEditing(false)
    if (!trimmed || trimmed === value) {
      setDraftValue(value)
      return
    }
    await onSave(trimmed)
  }

  if (editing) {
    return (
      <Input
        type="text"
        autoFocus
        value={draftValue}
        disabled={disabled}
        onChange={(e) => setDraftValue(e.target.value)}
        onBlur={() => void commit()}
        onKeyDown={(e) => {
          if (e.key === 'Enter') void commit()
          if (e.key === 'Escape') {
            setDraftValue(value)
            setEditing(false)
          }
        }}
        className="h-7 max-w-md px-2 text-sm"
      />
    )
  }

  return (
    <span
      onDoubleClick={() => {
        if (!disabled) setEditing(true)
      }}
      className={`group/title inline-flex items-center gap-1.5 ${className}`}
    >
      <span>{value}</span>
      {!disabled && (
        <button
          type="button"
          onClick={() => setEditing(true)}
          className="rounded p-0.5 text-[#64748B] opacity-0 transition-opacity hover:text-[#0F172A] group-hover/title:opacity-100 dark:hover:text-slate-100"
          aria-label={`Edit ${value}`}
          title="Rename"
        >
          <Pencil className="h-3 w-3" strokeWidth={1.75} />
        </button>
      )}
    </span>
  )
}

export function SyllabusReviewPage() {
  const { documentId } = useParams<{ documentId: string }>()
  const navigate = useNavigate()
  const { getToken } = useAuth()

  const [draft, setDraft] = useState<SyllabusDraftOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [showPreview, setShowPreview] = useState(true)

  const [searchQuery, setSearchQuery] = useState('')
  const [showDeleted, setShowDeleted] = useState(false)
  const [collapsedIds, setCollapsedIds] = useState<Set<string>>(new Set())
  const [auditOpen, setAuditOpen] = useState(true)
  const [auditTargetUnitId, setAuditTargetUnitId] = useState<string>('')

  const [mutating, setMutating] = useState(false)
  const [banner, setBanner] = useState<BannerState | null>(null)

  const [addTarget, setAddTarget] = useState<AddTopicTarget | null>(null)
  const [newTopicTitle, setNewTopicTitle] = useState('')
  const [newTopicType, setNewTopicType] = useState<TopicItemType>('topic')

  const [moveModal, setMoveModal] = useState<MoveModalState | null>(null)
  const [moveUnitId, setMoveUnitId] = useState('')
  const [moveChapterId, setMoveChapterId] = useState('')

  const [confirmOpen, setConfirmOpen] = useState(false)
  const [draggedTopicId, setDraggedTopicId] = useState<string | null>(null)

  const loadDraft = useCallback(async () => {
    if (!documentId) return
    setLoading(true)
    setLoadError(null)
    try {
      const token = await getToken()
      const data = await syllabusService.getDraft(documentId, token, true)
      setDraft(data)
      const firstUnit = data.subjects[0]?.units[0]?.id ?? ''
      setAuditTargetUnitId((prev) => prev || firstUnit)
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Failed to load syllabus draft')
    } finally {
      setLoading(false)
    }
  }, [documentId, getToken])

  useEffect(() => {
    void loadDraft()
  }, [loadDraft])

  useEffect(() => {
    if (!documentId) return
    let cancelled = false
    const loadPreview = async () => {
      try {
        const token = await getToken()
        const res = await documentsService.getPreviewUrl(documentId, token)
        if (!cancelled) setPreviewUrl(res.signed_url)
      } catch (err) {
        if (!cancelled) {
          setPreviewError(err instanceof Error ? err.message : 'Preview unavailable')
        }
      }
    }
    void loadPreview()
    return () => {
      cancelled = true
    }
  }, [documentId, getToken])

  const allCollapsibleIds = useMemo(
    () => (draft ? collectAllCollapsibleIds(draft.subjects) : []),
    [draft],
  )
  const allCollapsed =
    allCollapsibleIds.length > 0 && allCollapsibleIds.every((id) => collapsedIds.has(id))

  const toggleCollapse = (key: string) => {
    setCollapsedIds((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  const toggleExpandAll = () => {
    if (allCollapsed) setCollapsedIds(new Set())
    else setCollapsedIds(new Set(allCollapsibleIds))
  }

  const runMutation = async (fn: (token: string | null) => Promise<void>, successMessage?: string) => {
    setMutating(true)
    setBanner(null)
    try {
      const token = await getToken()
      await fn(token)
      await loadDraft()
      if (successMessage) setBanner({ type: 'success', message: successMessage })
    } catch (err) {
      setBanner({
        type: 'error',
        message: err instanceof Error ? err.message : 'Operation failed',
      })
    } finally {
      setMutating(false)
    }
  }

  const allUnits = useMemo(() => {
    if (!draft) return []
    return draft.subjects.flatMap((s) =>
      s.units.map((u) => ({
        subjectId: s.id,
        subjectName: s.name,
        unit: u,
      })),
    )
  }, [draft])

  const handleReorderSiblings = async (
    siblings: TopicTreeOut[],
    unitId: string,
    chapterId: string | null,
    parentTopicId: string | null,
    fromIndex: number,
    toIndex: number,
  ) => {
    if (toIndex < 0 || toIndex >= siblings.length || fromIndex === toIndex) return
    const activeSiblings = siblings.filter((s) => !s.is_deleted)
    const fromId = siblings[fromIndex]?.id
    const toId = siblings[toIndex]?.id
    const aIdx = activeSiblings.findIndex((s) => s.id === fromId)
    const bIdx = activeSiblings.findIndex((s) => s.id === toId)
    if (aIdx < 0 || bIdx < 0) return

    const reordered = [...activeSiblings]
    const [moved] = reordered.splice(aIdx, 1)
    reordered.splice(bIdx, 0, moved)

    await runMutation(async (token) => {
      await syllabusService.reorderTopics(
        {
          parent_scope: {
            unit_id: unitId,
            chapter_id: chapterId,
            parent_topic_id: parentTopicId,
          },
          ordered_topic_ids: reordered.map((t) => t.id),
        },
        token,
      )
    })
  }

  const handleDropOnTopic = async (
    siblings: TopicTreeOut[],
    targetTopicId: string,
    unitId: string,
    chapterId: string | null,
    parentTopicId: string | null,
  ) => {
    if (!draggedTopicId || draggedTopicId === targetTopicId) return
    const fromIdx = siblings.findIndex((t) => t.id === draggedTopicId)
    const toIdx = siblings.findIndex((t) => t.id === targetTopicId)
    setDraggedTopicId(null)
    if (fromIdx < 0 || toIdx < 0) return
    await handleReorderSiblings(siblings, unitId, chapterId, parentTopicId, fromIdx, toIdx)
  }

  const handleAddTopicSubmit = async () => {
    if (!addTarget || !newTopicTitle.trim()) return
    const title = newTopicTitle.trim()
    const target = addTarget
    setAddTarget(null)
    setNewTopicTitle('')
    await runMutation(async (token) => {
      await syllabusService.createTopic(
        {
          subject_id: target.subjectId,
          unit_id: target.unitId,
          chapter_id: target.chapterId,
          parent_topic_id: target.parentTopicId,
          title,
          item_type: newTopicType,
        },
        token,
      )
    }, `Added "${title}".`)
  }

  const handleMoveSubmit = async () => {
    if (!moveModal || !moveUnitId) return
    const unitEntry = allUnits.find((u) => u.unit.id === moveUnitId)
    if (!unitEntry) return
    const topicId = moveModal.topic.id
    setMoveModal(null)
    await runMutation(async (token) => {
      await syllabusService.moveTopic(
        topicId,
        {
          target_subject_id: unitEntry.subjectId,
          target_unit_id: unitEntry.unit.id,
          target_chapter_id: moveChapterId || null,
          target_parent_topic_id: null,
        },
        token,
      )
    }, 'Topic moved.')
  }

  const handleConfirmSyllabus = async () => {
    if (!documentId) return
    setMutating(true)
    setBanner(null)
    try {
      const token = await getToken()
      await syllabusService.confirmSyllabus(documentId, token)
      setConfirmOpen(false)
      navigate('/documents')
    } catch (err) {
      setConfirmOpen(false)
      setBanner({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to confirm syllabus',
      })
    } finally {
      setMutating(false)
    }
  }

  const renderTopicList = (
    topics: TopicTreeOut[],
    unitId: string,
    chapterId: string | null,
    parentTopicId: string | null,
    depth = 0,
  ) => {
    if (topics.length === 0) return null

    return (
      <ul
        className={
          depth > 0
            ? 'ml-5 mt-1.5 space-y-1.5 border-l border-[#E2E8F0] pl-3 dark:border-slate-800'
            : 'space-y-1.5'
        }
      >
        {topics.map((topic, idx) => {
          const topicKey = `topic:${topic.id}`
          const isCollapsed = collapsedIds.has(topicKey)
          const hasChildren = topic.subtopics.length > 0

          return (
            <li
              key={topic.id}
              draggable={!topic.is_deleted && !mutating}
              onDragStart={(e: DragEvent<HTMLLIElement>) => {
                e.stopPropagation()
                setDraggedTopicId(topic.id)
              }}
              onDragOver={(e: DragEvent<HTMLLIElement>) => {
                if (!topic.is_deleted) e.preventDefault()
              }}
              onDrop={(e: DragEvent<HTMLLIElement>) => {
                e.preventDefault()
                e.stopPropagation()
                void handleDropOnTopic(topics, topic.id, unitId, chapterId, parentTopicId)
              }}
              className={`rounded-lg border px-3 py-2 text-sm transition-colors ${
                topic.is_deleted
                  ? 'border-[#E2E8F0] bg-[#F1F5F9]/60 opacity-60 dark:border-slate-800 dark:bg-slate-900/50'
                  : 'border-[#E2E8F0] bg-white hover:bg-slate-50/80 dark:border-slate-800 dark:bg-slate-900 dark:hover:bg-slate-800/50'
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex min-w-0 flex-1 items-start gap-1.5">
                  {!topic.is_deleted && (
                    <GripVertical
                      className="mt-1 h-3.5 w-3.5 shrink-0 cursor-grab text-[#64748B]"
                      strokeWidth={1.75}
                    />
                  )}

                  {hasChildren ? (
                    <button
                      type="button"
                      onClick={() => toggleCollapse(topicKey)}
                      className="mt-0.5 rounded p-0.5 text-[#64748B] hover:text-[#0F172A] dark:hover:text-slate-200"
                      aria-label={isCollapsed ? 'Expand subtopics' : 'Collapse subtopics'}
                    >
                      {isCollapsed ? (
                        <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
                      )}
                    </button>
                  ) : (
                    <span className="w-4 shrink-0" />
                  )}

                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {topic.original_numbering && (
                        <span className="font-mono text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                          {topic.original_numbering}
                        </span>
                      )}
                      <InlineTitle
                        value={topic.title}
                        disabled={mutating || topic.is_deleted}
                        className={`font-medium text-[#0F172A] dark:text-slate-100 ${
                          topic.is_deleted ? 'line-through' : ''
                        }`}
                        onSave={async (nextTitle) => {
                          await runMutation(async (token) => {
                            await syllabusService.updateTopic(topic.id, { title: nextTitle }, token)
                          })
                        }}
                      />
                    </div>

                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      <Badge variant="outline">
                        {topic.is_ai_extracted ? 'AI' : 'Manual'}
                      </Badge>

                      {topic.source_page !== null && (
                        <Badge variant="outline" className="tabular-nums">
                          p. {topic.source_page}
                        </Badge>
                      )}

                      {topic.item_type && !['topic', 'subtopic'].includes(topic.item_type) && (
                        <Badge variant="info">{topic.item_type.replace('_', ' ')}</Badge>
                      )}

                      {topic.needs_verification && !topic.is_deleted && (
                        <button
                          type="button"
                          disabled={mutating}
                          onClick={() =>
                            void runMutation(async (token) => {
                              await syllabusService.updateTopic(
                                topic.id,
                                { is_verified: true, needs_verification: false },
                                token,
                              )
                            }, 'Marked topic as verified.')
                          }
                          title={topic.verification_reason || 'Click to mark verified'}
                        >
                          <Badge variant="warning" className="cursor-pointer">
                            <Check className="h-3 w-3" strokeWidth={1.75} />
                            Verify
                          </Badge>
                        </button>
                      )}

                      {topic.is_potential_duplicate && (
                        <Badge variant="warning">Duplicate?</Badge>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1">
                  {topic.is_deleted ? (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={mutating}
                      onClick={() =>
                        void runMutation(async (token) => {
                          await syllabusService.restoreTopic(topic.id, token)
                        }, `Restored "${topic.title}".`)
                      }
                    >
                      <RotateCcw className="h-3 w-3" strokeWidth={1.75} />
                      Restore
                    </Button>
                  ) : (
                    <>
                      <button
                        type="button"
                        disabled={mutating || idx === 0}
                        onClick={() =>
                          void handleReorderSiblings(
                            topics,
                            unitId,
                            chapterId,
                            parentTopicId,
                            idx,
                            idx - 1,
                          )
                        }
                        className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A] disabled:opacity-30 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                        aria-label="Move up"
                      >
                        <ArrowUp className="h-3.5 w-3.5" strokeWidth={1.75} />
                      </button>
                      <button
                        type="button"
                        disabled={mutating || idx === topics.length - 1}
                        onClick={() =>
                          void handleReorderSiblings(
                            topics,
                            unitId,
                            chapterId,
                            parentTopicId,
                            idx,
                            idx + 1,
                          )
                        }
                        className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A] disabled:opacity-30 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                        aria-label="Move down"
                      >
                        <ArrowDown className="h-3.5 w-3.5" strokeWidth={1.75} />
                      </button>
                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() => {
                          setAddTarget({
                            subjectId: topic.subject_id,
                            unitId: topic.unit_id,
                            chapterId: topic.chapter_id,
                            parentTopicId: topic.id,
                            label: `Subtopic under "${topic.title}"`,
                          })
                          setNewTopicType('subtopic')
                        }}
                        className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A] dark:hover:bg-slate-800 dark:hover:text-slate-100"
                        aria-label="Add subtopic"
                      >
                        <Plus className="h-3.5 w-3.5" strokeWidth={1.75} />
                      </button>
                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() => {
                          setMoveModal({ topic })
                          setMoveUnitId(topic.unit_id)
                          setMoveChapterId(topic.chapter_id ?? '')
                        }}
                        className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A] dark:hover:bg-slate-800 dark:hover:text-slate-100"
                        aria-label="Move topic"
                      >
                        <ArrowRightLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
                      </button>
                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() =>
                          void runMutation(async (token) => {
                            await syllabusService.deleteTopic(topic.id, token)
                          }, `Deleted "${topic.title}".`)
                        }
                        className="rounded p-1 text-[#64748B] hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/40 dark:hover:text-red-400"
                        aria-label="Delete topic"
                      >
                        <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                      </button>
                    </>
                  )}
                </div>
              </div>

              {hasChildren &&
                !isCollapsed &&
                renderTopicList(topic.subtopics, unitId, chapterId, topic.id, depth + 1)}
            </li>
          )
        })}
      </ul>
    )
  }

  if (loading) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="h-14 animate-pulse rounded-xl bg-slate-200 dark:bg-slate-800" />
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="h-[70vh] animate-pulse rounded-xl bg-slate-200 dark:bg-slate-800" />
          <div className="h-[70vh] animate-pulse rounded-xl bg-slate-200 dark:bg-slate-800" />
        </div>
      </div>
    )
  }

  if (loadError || !draft) {
    return (
      <div className="space-y-4">
        <Link
          to="/documents"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#64748B] hover:text-[#0F172A] dark:text-slate-400"
        >
          <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
          Back to Documents
        </Link>
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-xl border border-red-200 bg-red-50 p-5 text-xs text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            <span>{loadError || 'Syllabus draft not found'}</span>
          </div>
          <Button variant="outline" size="sm" onClick={() => void loadDraft()}>
            Retry
          </Button>
        </div>
      </div>
    )
  }

  const audit = draft.audit_report
  const hasAuditWarnings =
    audit !== null &&
    (audit.potentially_missing_segments.length > 0 ||
      audit.unverified_count > 0 ||
      audit.potential_duplicate_count > 0)

  const previewKind = getPreviewKind(draft.original_filename)

  return (
    <div className="space-y-4">
      {/* Top Header & Toolbar */}
      <Card>
        <CardContent className="space-y-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-2.5">
              <Link to="/documents">
                <Button variant="outline" size="sm">
                  <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
                  Documents
                </Button>
              </Link>
              <h1 className="truncate text-base font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
                {draft.original_filename}
              </h1>
              <Badge variant="secondary" className="capitalize">
                {draft.processing_status.replace(/_/g, ' ')}
              </Badge>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => setShowPreview((v) => !v)}>
                {showPreview ? (
                  <EyeOff className="h-3.5 w-3.5" strokeWidth={1.75} />
                ) : (
                  <Eye className="h-3.5 w-3.5" strokeWidth={1.75} />
                )}
                {showPreview ? 'Hide Preview' : 'Show Preview'}
              </Button>

              {draft.processing_status === 'ready_for_review' && (
                <Button size="sm" disabled={mutating} onClick={() => setConfirmOpen(true)}>
                  <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                  Confirm Syllabus
                </Button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="relative min-w-[200px] flex-1">
              <Search
                className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#64748B]"
                strokeWidth={1.75}
              />
              <Input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter topics..."
                className="pl-9"
              />
            </div>

            <Button variant="outline" size="sm" onClick={toggleExpandAll}>
              {allCollapsed ? 'Expand All' : 'Collapse All'}
            </Button>

            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-[#64748B] dark:text-slate-300">
              <input
                type="checkbox"
                checked={showDeleted}
                onChange={(e) => setShowDeleted(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-300 text-[#0F172A]"
              />
              Show Deleted
            </label>
          </div>
        </CardContent>
      </Card>

      {banner && (
        <div
          role="status"
          className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs font-medium ${
            banner.type === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200'
              : 'border-red-200 bg-red-50 text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200'
          }`}
        >
          <span>{banner.message}</span>
          <button type="button" onClick={() => setBanner(null)} aria-label="Dismiss">
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>
      )}

      {/* Split Screen */}
      <div className={`grid gap-5 ${showPreview ? 'lg:grid-cols-12' : 'grid-cols-1'}`}>
        {showPreview && (
          <Card className="p-3 lg:col-span-5">
            <div className="mb-2 px-1">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B] dark:text-slate-400">
                Original Document
              </span>
            </div>
            {previewError ? (
              <div className="rounded-lg border border-[#E2E8F0] bg-[#FAFAFA] p-6 text-center text-xs text-[#64748B] dark:border-slate-800 dark:bg-slate-950">
                {previewError}
              </div>
            ) : !previewUrl ? (
              <div className="flex h-[70vh] items-center justify-center rounded-lg bg-[#FAFAFA] dark:bg-slate-950">
                <Loader2 className="h-4 w-4 animate-spin text-[#64748B]" strokeWidth={1.75} />
              </div>
            ) : previewKind === 'pdf' ? (
              <iframe
                src={previewUrl}
                title={draft.original_filename}
                className="h-[75vh] w-full rounded-lg border border-[#E2E8F0] dark:border-slate-800"
              />
            ) : previewKind === 'image' ? (
              <img
                src={previewUrl}
                alt={draft.original_filename}
                className="max-h-[75vh] w-full rounded-lg border border-[#E2E8F0] object-contain dark:border-slate-800"
              />
            ) : (
              <div className="py-12 text-center">
                <FileText className="mx-auto h-8 w-8 text-[#64748B]" strokeWidth={1.75} />
                <p className="mt-2 text-xs text-[#64748B] dark:text-slate-400">
                  Word documents cannot be previewed inline.
                </p>
                <a href={previewUrl} target="_blank" rel="noreferrer" className="mt-3 inline-flex">
                  <Button size="sm">Open / Download Original</Button>
                </a>
              </div>
            )}
          </Card>
        )}

        <div className={`space-y-4 ${showPreview ? 'lg:col-span-7' : 'col-span-1'}`}>
          {hasAuditWarnings && audit && (
            <Card className="border-amber-200 bg-amber-50/50 dark:border-amber-900/60 dark:bg-amber-950/20">
              <CardContent className="p-4">
                <button
                  type="button"
                  onClick={() => setAuditOpen((o) => !o)}
                  className="flex w-full items-center justify-between text-left"
                >
                  <div className="flex items-center gap-2 text-xs font-semibold tabular-nums text-amber-900 dark:text-amber-200">
                    <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400" strokeWidth={1.75} />
                    <span>
                      Advisory Audit: {audit.potentially_missing_segments.length} potentially missing,{' '}
                      {audit.unverified_count} unverified, {audit.potential_duplicate_count} duplicates
                    </span>
                  </div>
                  {auditOpen ? (
                    <ChevronDown className="h-4 w-4 text-amber-700" strokeWidth={1.75} />
                  ) : (
                    <ChevronRight className="h-4 w-4 text-amber-700" strokeWidth={1.75} />
                  )}
                </button>

                {auditOpen && (
                  <div className="mt-3 space-y-3">
                    {audit.advisory_note && (
                      <p className="text-xs text-amber-800 dark:text-amber-300">{audit.advisory_note}</p>
                    )}

                    {audit.potentially_missing_segments.length > 0 && allUnits.length > 0 && (
                      <div className="space-y-2">
                        <div className="flex flex-wrap items-center gap-2 text-xs text-amber-900 dark:text-amber-200">
                          <span>Add missing items to unit:</span>
                          <Select
                            value={auditTargetUnitId}
                            onChange={(e) => setAuditTargetUnitId(e.target.value)}
                            className="h-7"
                          >
                            {allUnits.map((entry) => (
                              <option key={entry.unit.id} value={entry.unit.id}>
                                {entry.subjectName} — Unit {entry.unit.unit_number}: {entry.unit.title}
                              </option>
                            ))}
                          </Select>
                        </div>

                        <ul className="max-h-48 space-y-1.5 overflow-y-auto">
                          {audit.potentially_missing_segments.map((seg, i) => (
                            <li
                              key={`${seg.source_page}-${i}`}
                              className="flex items-center justify-between gap-2 rounded-lg border border-amber-200 bg-white px-3 py-1.5 text-xs dark:border-amber-900/50 dark:bg-slate-900"
                            >
                              <div className="min-w-0 flex-1">
                                <span className="mr-2 font-mono text-[11px] tabular-nums text-amber-700 dark:text-amber-400">
                                  p. {seg.source_page}
                                </span>
                                <span className="text-[#0F172A] dark:text-slate-200">{seg.text}</span>
                              </div>
                              <Button
                                size="sm"
                                disabled={mutating || !auditTargetUnitId}
                                onClick={() => {
                                  const unitEntry = allUnits.find(
                                    (u) => u.unit.id === auditTargetUnitId,
                                  )
                                  if (!unitEntry) return
                                  void runMutation(async (token) => {
                                    await syllabusService.createTopic(
                                      {
                                        subject_id: unitEntry.subjectId,
                                        unit_id: unitEntry.unit.id,
                                        title: seg.text,
                                        item_type: 'topic',
                                      },
                                      token,
                                    )
                                  }, `Added "${seg.text}" to unit.`)
                                }}
                                className="h-7 px-2 text-[11px]"
                              >
                                <Plus className="h-3 w-3" strokeWidth={1.75} />
                                Add
                              </Button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {draft.subjects.length === 0 ? (
            <Card>
              <CardContent className="p-10 text-center text-xs text-[#64748B] dark:text-slate-400">
                No extracted subjects found for this document.
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-4">
              {draft.subjects.map((subject: SubjectTreeOut) => {
                const subjKey = `subject:${subject.id}`
                const subjCollapsed = collapsedIds.has(subjKey)

                return (
                  <Card key={subject.id}>
                    <CardContent className="p-4">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => toggleCollapse(subjKey)}
                          className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9] dark:hover:bg-slate-800"
                        >
                          {subjCollapsed ? (
                            <ChevronRight className="h-4 w-4" strokeWidth={1.75} />
                          ) : (
                            <ChevronDown className="h-4 w-4" strokeWidth={1.75} />
                          )}
                        </button>
                        <InlineTitle
                          value={subject.name}
                          disabled={mutating}
                          className="text-base font-semibold tracking-tight text-[#0F172A] dark:text-slate-50"
                          onSave={async (nextName) => {
                            await runMutation(async (token) => {
                              await syllabusService.updateSubject(
                                subject.id,
                                { name: nextName },
                                token,
                              )
                            })
                          }}
                        />
                        {subject.code && <Badge variant="outline">{subject.code}</Badge>}
                      </div>

                      {!subjCollapsed && (
                        <div className="mt-3 space-y-3">
                          {subject.units.map((unit: UnitTreeOut) => {
                            const unitKey = `unit:${unit.id}`
                            const unitCollapsed = collapsedIds.has(unitKey)
                            const filteredDirectTopics = filterTopicList(
                              unit.topics,
                              searchQuery,
                              showDeleted,
                            )

                            return (
                              <div
                                key={unit.id}
                                className="rounded-lg border border-[#E2E8F0] bg-[#FAFAFA] p-3 dark:border-slate-800 dark:bg-slate-950/50"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-1.5">
                                    <button
                                      type="button"
                                      onClick={() => toggleCollapse(unitKey)}
                                      className="rounded p-0.5 text-[#64748B] hover:bg-[#F1F5F9] dark:hover:bg-slate-800"
                                    >
                                      {unitCollapsed ? (
                                        <ChevronRight className="h-4 w-4" strokeWidth={1.75} />
                                      ) : (
                                        <ChevronDown className="h-4 w-4" strokeWidth={1.75} />
                                      )}
                                    </button>
                                    <span className="text-xs font-semibold uppercase tracking-wide text-[#64748B] dark:text-slate-400">
                                      Unit {unit.unit_number}
                                    </span>
                                    <InlineTitle
                                      value={unit.title}
                                      disabled={mutating}
                                      className="text-sm font-semibold tracking-tight text-[#0F172A] dark:text-slate-100"
                                      onSave={async (nextTitle) => {
                                        await runMutation(async (token) => {
                                          await syllabusService.updateUnit(
                                            unit.id,
                                            { title: nextTitle },
                                            token,
                                          )
                                        })
                                      }}
                                    />
                                  </div>

                                  <Button
                                    variant="outline"
                                    size="sm"
                                    disabled={mutating}
                                    onClick={() => {
                                      setAddTarget({
                                        subjectId: subject.id,
                                        unitId: unit.id,
                                        chapterId: null,
                                        parentTopicId: null,
                                        label: `Unit ${unit.unit_number}: ${unit.title}`,
                                      })
                                      setNewTopicType('topic')
                                    }}
                                    className="h-7 px-2 text-xs"
                                  >
                                    <Plus className="h-3 w-3" strokeWidth={1.75} />
                                    Add Topic
                                  </Button>
                                </div>

                                {!unitCollapsed && (
                                  <div className="mt-2.5 space-y-2.5">
                                    {renderTopicList(filteredDirectTopics, unit.id, null, null)}

                                    {unit.chapters.map((chapter: ChapterTreeOut) => {
                                      const chapKey = `chapter:${chapter.id}`
                                      const chapCollapsed = collapsedIds.has(chapKey)
                                      const filteredChapTopics = filterTopicList(
                                        chapter.topics,
                                        searchQuery,
                                        showDeleted,
                                      )

                                      return (
                                        <div
                                          key={chapter.id}
                                          className="rounded-lg border border-[#E2E8F0] bg-white p-2.5 dark:border-slate-800 dark:bg-slate-900"
                                        >
                                          <div className="flex flex-wrap items-center justify-between gap-2">
                                            <div className="flex items-center gap-1.5">
                                              <button
                                                type="button"
                                                onClick={() => toggleCollapse(chapKey)}
                                                className="rounded p-0.5 text-[#64748B] hover:text-[#0F172A] dark:hover:text-slate-200"
                                              >
                                                {chapCollapsed ? (
                                                  <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                                                ) : (
                                                  <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
                                                )}
                                              </button>
                                              <span className="text-xs font-medium text-[#64748B] dark:text-slate-400">
                                                Ch. {chapter.chapter_number}
                                              </span>
                                              <InlineTitle
                                                value={chapter.title}
                                                disabled={mutating}
                                                className="text-sm font-medium text-[#0F172A] dark:text-slate-100"
                                                onSave={async (nextTitle) => {
                                                  await runMutation(async (token) => {
                                                    await syllabusService.updateChapter(
                                                      chapter.id,
                                                      { title: nextTitle },
                                                      token,
                                                    )
                                                  })
                                                }}
                                              />
                                            </div>

                                            <Button
                                              variant="outline"
                                              size="sm"
                                              disabled={mutating}
                                              onClick={() => {
                                                setAddTarget({
                                                  subjectId: subject.id,
                                                  unitId: unit.id,
                                                  chapterId: chapter.id,
                                                  parentTopicId: null,
                                                  label: `Chapter ${chapter.chapter_number}: ${chapter.title}`,
                                                })
                                                setNewTopicType('topic')
                                              }}
                                              className="h-7 px-2 text-[11px]"
                                            >
                                              <Plus className="h-3 w-3" strokeWidth={1.75} />
                                              Add Topic
                                            </Button>
                                          </div>

                                          {!chapCollapsed && (
                                            <div className="mt-2">
                                              {renderTopicList(
                                                filteredChapTopics,
                                                unit.id,
                                                chapter.id,
                                                null,
                                              )}
                                            </div>
                                          )}
                                        </div>
                                      )
                                    })}
                                  </div>
                                )}
                              </div>
                            )
                          })}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                )
              })}
            </div>
          )}
        </div>
      </div>

      {/* Add Topic Dialog */}
      <Dialog open={addTarget !== null} onOpenChange={(open) => !open && setAddTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Add Manual Item</DialogTitle>
            <DialogDescription>{addTarget?.label}</DialogDescription>
          </DialogHeader>
          <div className="mt-3 space-y-3">
            <div>
              <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                Title
              </label>
              <Input
                type="text"
                autoFocus
                value={newTopicTitle}
                onChange={(e) => setNewTopicTitle(e.target.value)}
                placeholder="Enter topic title..."
                className="mt-1"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                Item Type
              </label>
              <Select
                value={newTopicType}
                onChange={(e) => setNewTopicType(e.target.value as TopicItemType)}
                className="mt-1 w-full"
              >
                <option value="topic">Topic</option>
                <option value="subtopic">Subtopic</option>
                <option value="practical">Practical</option>
                <option value="lab">Lab</option>
                <option value="assignment">Assignment</option>
                <option value="learning_outcome">Learning Outcome</option>
              </Select>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAddTarget(null)}>
              Cancel
            </Button>
            <Button disabled={mutating || !newTopicTitle.trim()} onClick={() => void handleAddTopicSubmit()}>
              Add
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Move Topic Dialog */}
      <Dialog open={moveModal !== null} onOpenChange={(open) => !open && setMoveModal(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Move &ldquo;{moveModal?.topic.title}&rdquo;</DialogTitle>
          </DialogHeader>
          <div className="mt-3 space-y-3">
            <div>
              <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                Target Unit
              </label>
              <Select
                value={moveUnitId}
                onChange={(e) => {
                  setMoveUnitId(e.target.value)
                  setMoveChapterId('')
                }}
                className="mt-1 w-full"
              >
                {allUnits.map((entry) => (
                  <option key={entry.unit.id} value={entry.unit.id}>
                    {entry.subjectName} — Unit {entry.unit.unit_number}: {entry.unit.title}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                Target Chapter (optional)
              </label>
              <Select
                value={moveChapterId}
                onChange={(e) => setMoveChapterId(e.target.value)}
                className="mt-1 w-full"
              >
                <option value="">Direct under Unit (no chapter)</option>
                {(allUnits.find((u) => u.unit.id === moveUnitId)?.unit.chapters ?? []).map(
                  (chap) => (
                    <option key={chap.id} value={chap.id}>
                      Ch. {chap.chapter_number}: {chap.title}
                    </option>
                  ),
                )}
              </Select>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setMoveModal(null)}>
              Cancel
            </Button>
            <Button disabled={mutating || !moveUnitId} onClick={() => void handleMoveSubmit()}>
              Move
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Confirm Syllabus Dialog */}
      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Confirm syllabus structure?</DialogTitle>
            <DialogDescription>
              Confirming marks this syllabus as verified and ready for study planning. You can still return later to view or edit topics.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" disabled={mutating} onClick={() => setConfirmOpen(false)}>
              Cancel
            </Button>
            <Button disabled={mutating} onClick={() => void handleConfirmSyllabus()}>
              {mutating && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />}
              Confirm Syllabus
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
