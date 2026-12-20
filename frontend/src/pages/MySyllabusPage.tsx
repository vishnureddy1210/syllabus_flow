import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useAuth } from "@clerk/react"
import {
  AlertCircle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  FileText,
  Loader2,
  Play,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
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
import { Input, Select, Textarea } from '../components/ui/input'
import { ColdStartNotice } from '../components/ui/ColdStartNotice'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '../components/ui/sheet'
import { Skeleton } from '../components/ui/skeleton'
import { useFocusTimer } from '../contexts/FocusTimerContext'
import { getCached, invalidateCache, setCached } from '../lib/swrCache'
import { ApiError } from '../services/api'
import { progressService } from '../services/progress'
import { syllabusService } from '../services/syllabus'
import type {
  SearchResultOut,
  SearchSort,
  SearchTopicItem,
  SubjectProgressOut,
  TopicHistoryOut,
  TopicPriority,
  TopicStatus,
  UnitProgressOut,
} from '../types/progress'
import type { ChapterTreeOut, SubjectTreeOut, TopicTreeOut, UnitTreeOut } from '../types/syllabus'

const PAGE_SIZE = 25

function getStatusBadgeVariant(
  status: string,
): 'success' | 'info' | 'warning' | 'secondary' {
  switch (status) {
    case 'completed':
      return 'success'
    case 'in_progress':
      return 'info'
    case 'needs_revision':
      return 'warning'
    default:
      return 'secondary'
  }
}

function getPriorityBadgeVariant(priority: string): 'destructive' | 'secondary' | 'outline' {
  if (priority === 'high' || priority === 'critical') return 'destructive'
  if (priority === 'low') return 'outline'
  return 'secondary'
}

function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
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

function patchTopicInList(
  topics: TopicTreeOut[],
  topicId: string,
  updater: (t: TopicTreeOut) => TopicTreeOut,
): TopicTreeOut[] {
  return topics.map((t) => {
    const nextSubs = patchTopicInList(t.subtopics, topicId, updater)
    if (t.id === topicId) {
      return updater({ ...t, subtopics: nextSubs })
    }
    return { ...t, subtopics: nextSubs }
  })
}

function patchTopicInTree(
  tree: SubjectTreeOut,
  topicId: string,
  updater: (t: TopicTreeOut) => TopicTreeOut,
): SubjectTreeOut {
  return {
    ...tree,
    units: tree.units.map((u) => ({
      ...u,
      topics: patchTopicInList(u.topics, topicId, updater),
      chapters: u.chapters.map((c) => ({
        ...c,
        topics: patchTopicInList(c.topics, topicId, updater),
      })),
    })),
  }
}

function findTopicInTree(tree: SubjectTreeOut | null, topicId: string): TopicTreeOut | null {
  if (!tree) return null
  const searchList = (list: TopicTreeOut[]): TopicTreeOut | null => {
    for (const t of list) {
      if (t.id === topicId) return t
      const found = searchList(t.subtopics)
      if (found) return found
    }
    return null
  }
  for (const u of tree.units) {
    const direct = searchList(u.topics)
    if (direct) return direct
    for (const c of u.chapters) {
      const inChap = searchList(c.topics)
      if (inChap) return inChap
    }
  }
  return null
}

interface DrawerTopic {
  id: string
  title: string
  status: string
  priority: string
  difficultyRating: number
  estimatedMinutes: string
  actualMinutes: string
  startedAt: string | null
  completedAt: string | null
  sourcePage: number | null
}

export function MySyllabusPage() {
  const { getToken } = useAuth()
  const { startTopicFocus } = useFocusTimer()
  const [searchParams, setSearchParams] = useSearchParams()
  const searchInputRef = useRef<HTMLInputElement | null>(null)

  const cachedSubjects = getCached<SubjectProgressOut[]>('progress:subjects')
  const [subjects, setSubjects] = useState<SubjectProgressOut[]>(cachedSubjects ?? [])
  const [selectedSubjectId, setSelectedSubjectId] = useState<string>(
    () => searchParams.get('subjectId') || cachedSubjects?.[0]?.subject_id || '',
  )
  const initialSubjectKey = selectedSubjectId ? `progress:subject:${selectedSubjectId}` : ''
  const cachedSubjectBundle = initialSubjectKey
    ? getCached<{ tree: SubjectTreeOut; units: UnitProgressOut[] }>(initialSubjectKey)
    : null
  const [subjectTree, setSubjectTree] = useState<SubjectTreeOut | null>(
    cachedSubjectBundle?.tree ?? null,
  )
  const [unitProgress, setUnitProgress] = useState<UnitProgressOut[]>(
    cachedSubjectBundle?.units ?? [],
  )

  const [loadingSubjects, setLoadingSubjects] = useState(!cachedSubjects)
  const [loadingTree, setLoadingTree] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [collapsedUnits, setCollapsedUnits] = useState<Set<string>>(new Set())
  const [busyTopicId, setBusyTopicId] = useState<string | null>(null)

  // Search & Filter state
  const [searchInput, setSearchInput] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [filterSubjectId, setFilterSubjectId] = useState('')
  const [filterStatus, setFilterStatus] = useState('')
  const [filterPriority, setFilterPriority] = useState('')
  const [filterDifficulty, setFilterDifficulty] = useState('')
  const [sortBy, setSortBy] = useState<SearchSort>('syllabus_order')
  const [searchOffset, setSearchOffset] = useState(0)
  const [searchResult, setSearchResult] = useState<SearchResultOut | null>(null)
  const [searching, setSearching] = useState(false)

  // Topic Detail Drawer state
  const [drawerTopic, setDrawerTopic] = useState<DrawerTopic | null>(null)
  const [noteContent, setNoteContent] = useState('')
  const [history, setHistory] = useState<TopicHistoryOut[]>([])
  const [loadingDrawer, setLoadingDrawer] = useState(false)
  const [savingTracking, setSavingTracking] = useState(false)
  const [savingNote, setSavingNote] = useState(false)
  const [drawerMessage, setDrawerMessage] = useState<string | null>(null)

  // AI Study Assist state
  const [aiMode, setAiMode] = useState<'cheatsheet' | 'quiz' | null>(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState<string | null>(null)
  const [aiRateLimited, setAiRateLimited] = useState(false)

  // Delete Subject Confirmation state
  const [deleteSubjectTarget, setDeleteSubjectTarget] = useState<SubjectProgressOut | null>(null)
  const [deletingSubject, setDeletingSubject] = useState(false)
  const [cheatsheetMd, setCheatsheetMd] = useState<string | null>(null)
  const [quizQuestions, setQuizQuestions] = useState<
    { question: string; options: string[]; correct_index: number; explanation: string }[]
  >([])
  const [quizAnswers, setQuizAnswers] = useState<Record<number, number>>({})

  useEffect(() => {
    if (searchParams.get('focusSearch') === '1') {
      searchInputRef.current?.focus()
      const next = new URLSearchParams(searchParams)
      next.delete('focusSearch')
      setSearchParams(next, { replace: true })
    }
  }, [searchParams, setSearchParams])

  // Debounce search input (300ms)
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput)
      setSearchOffset(0)
    }, 300)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  const isSearchActive = Boolean(
    debouncedQuery.trim() ||
      filterSubjectId ||
      filterStatus ||
      filterPriority ||
      filterDifficulty ||
      sortBy !== 'syllabus_order',
  )

  const loadSubjects = useCallback(async () => {
    const cached = getCached<SubjectProgressOut[]>('progress:subjects')
    if (!cached) {
      setLoadingSubjects(true)
    }
    setError(null)
    try {
      const token = await getToken()
      const list = await progressService.getSubjectProgress(token)
      setSubjects(list)
      setCached('progress:subjects', list)
      const paramSubj = searchParams.get('subjectId')
      if (paramSubj && list.some((s) => s.subject_id === paramSubj)) {
        setSelectedSubjectId(paramSubj)
      } else if (list.length > 0) {
        setSelectedSubjectId((prev) =>
          prev && list.some((s) => s.subject_id === prev) ? prev : list[0].subject_id,
        )
      }
    } catch (err) {
      if (!cached) {
        setError(err instanceof Error ? err.message : 'Failed to load subjects')
      }
    } finally {
      setLoadingSubjects(false)
    }
  }, [getToken, searchParams])

  useEffect(() => {
    void loadSubjects()
  }, [loadSubjects])

  const loadSubjectDetails = useCallback(
    async (subjectId: string) => {
      if (!subjectId) return
      const subjKey = `progress:subject:${subjectId}`
      const cached = getCached<{ tree: SubjectTreeOut; units: UnitProgressOut[] }>(subjKey)
      if (cached) {
        setSubjectTree(cached.tree)
        setUnitProgress(cached.units)
        setLoadingTree(false)
      } else {
        setLoadingTree(true)
      }
      setError(null)
      try {
        const token = await getToken()
        const [tree, units] = await Promise.all([
          progressService.getSubjectTree(subjectId, token),
          progressService.getUnitProgress(subjectId, token),
        ])
        setSubjectTree(tree)
        setUnitProgress(units)
        setCached(subjKey, { tree, units })
      } catch (err) {
        if (!cached) {
          setError(err instanceof Error ? err.message : 'Failed to load subject syllabus')
        }
      } finally {
        setLoadingTree(false)
      }
    },
    [getToken],
  )

  useEffect(() => {
    if (selectedSubjectId) {
      void loadSubjectDetails(selectedSubjectId)
    }
  }, [selectedSubjectId, loadSubjectDetails])

  useEffect(() => {
    if (!isSearchActive) {
      setSearchResult(null)
      return
    }
    let cancelled = false
    const runSearch = async () => {
      setSearching(true)
      try {
        const token = await getToken()
        const res = await progressService.searchTopics(
          {
            q: debouncedQuery,
            subject_id: filterSubjectId || undefined,
            status: filterStatus || undefined,
            priority: filterPriority || undefined,
            difficulty: filterDifficulty || undefined,
            sort: sortBy,
            limit: PAGE_SIZE,
            offset: searchOffset,
          },
          token,
        )
        if (!cancelled) setSearchResult(res)
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Search failed')
        }
      } finally {
        if (!cancelled) setSearching(false)
      }
    }
    void runSearch()
    return () => {
      cancelled = true
    }
  }, [
    isSearchActive,
    debouncedQuery,
    filterSubjectId,
    filterStatus,
    filterPriority,
    filterDifficulty,
    sortBy,
    searchOffset,
    getToken,
  ])

  const openDrawer = useCallback(
    async (topic: {
      id: string
      title: string
      status: string
      priority: string
      difficulty_rating?: number | null
      estimated_minutes?: number | null
      actual_minutes?: number | null
      started_at?: string | null
      completed_at?: string | null
      source_page?: number | null
    }) => {
      setDrawerTopic({
        id: topic.id,
        title: topic.title,
        status: topic.status,
        priority: topic.priority === 'critical' ? 'high' : topic.priority || 'medium',
        difficultyRating: topic.difficulty_rating ?? 3,
        estimatedMinutes:
          topic.estimated_minutes !== null && topic.estimated_minutes !== undefined
            ? String(topic.estimated_minutes)
            : '',
        actualMinutes:
          topic.actual_minutes !== null && topic.actual_minutes !== undefined
            ? String(topic.actual_minutes)
            : '',
        startedAt: topic.started_at ?? null,
        completedAt: topic.completed_at ?? null,
        sourcePage: topic.source_page ?? null,
      })
      setDrawerMessage(null)
      setAiMode(null)
      setAiError(null)
      setCheatsheetMd(null)
      setQuizQuestions([])
      setQuizAnswers({})
      setLoadingDrawer(true)
      try {
        const token = await getToken()
        const [noteRes, historyRes] = await Promise.all([
          progressService.getTopicNote(topic.id, token),
          progressService.getTopicHistory(topic.id, token),
        ])
        setNoteContent(noteRes?.content ?? '')
        setHistory(historyRes)
      } catch {
        setNoteContent('')
        setHistory([])
      } finally {
        setLoadingDrawer(false)
      }
    },
    [getToken],
  )

  useEffect(() => {
    const paramTopicId = searchParams.get('topicId')
    if (!paramTopicId || !subjectTree) return
    const found = findTopicInTree(subjectTree, paramTopicId)
    if (found) {
      void openDrawer(found)
      const nextParams = new URLSearchParams(searchParams)
      nextParams.delete('topicId')
      setSearchParams(nextParams, { replace: true })
    }
  }, [searchParams, subjectTree, openDrawer, setSearchParams])

  const handleStatusChange = async (topicId: string, nextStatus: TopicStatus) => {
    const prevTree = subjectTree
    const prevSearch = searchResult
    const prevDrawer = drawerTopic
    const prevUnits = unitProgress
    const prevSubjects = subjects

    setError(null)
    // Optimistically update tree, search results, and drawer immediately
    if (subjectTree) {
      setSubjectTree((prev) =>
        prev
          ? patchTopicInTree(prev, topicId, (t) => ({
              ...t,
              status: nextStatus,
            }))
          : prev,
      )
    }
    if (searchResult) {
      setSearchResult((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) =>
                item.id === topicId ? { ...item, status: nextStatus } : item,
              ),
            }
          : prev,
      )
    }
    if (drawerTopic?.id === topicId) {
      setDrawerTopic((prev) => (prev ? { ...prev, status: nextStatus } : prev))
    }

    setBusyTopicId(topicId)
    try {
      const token = await getToken()
      const res = await progressService.updateTopicStatus(topicId, nextStatus, token)

      setUnitProgress((prev) =>
        prev.map((u) => (u.unit_id === res.unit_progress.unit_id ? res.unit_progress : u)),
      )
      setSubjects((prev) =>
        prev.map((s) =>
          s.subject_id === res.subject_progress.subject_id ? res.subject_progress : s,
        ),
      )

      if (prevTree) {
        setSubjectTree((prev) =>
          prev
            ? patchTopicInTree(prev, topicId, (t) => ({
                ...t,
                status: res.status,
                started_at: res.started_at,
                completed_at: res.completed_at,
              }))
            : prev,
        )
      }

      if (prevSearch) {
        setSearchResult((prev) =>
          prev
            ? {
                ...prev,
                items: prev.items.map((item) =>
                  item.id === topicId ? { ...item, status: res.status } : item,
                ),
              }
            : prev,
        )
      }

      if (prevDrawer?.id === topicId) {
        setDrawerTopic((prev) =>
          prev
            ? {
                ...prev,
                status: res.status,
                startedAt: res.started_at,
                completedAt: res.completed_at,
              }
            : prev,
        )
        const hist = await progressService.getTopicHistory(topicId, token)
        setHistory(hist)
      }

      invalidateCache('dashboard:', 'analytics:', 'progress:')
    } catch (err) {
      // Revert optimistic state on failure
      setSubjectTree(prevTree)
      setSearchResult(prevSearch)
      setDrawerTopic(prevDrawer)
      setUnitProgress(prevUnits)
      setSubjects(prevSubjects)
      setError(err instanceof Error ? err.message : 'Failed to update topic status')
    } finally {
      setBusyTopicId(null)
    }
  }

  const handleSaveTracking = async () => {
    if (!drawerTopic) return
    setSavingTracking(true)
    setDrawerMessage(null)
    try {
      const token = await getToken()
      const est = drawerTopic.estimatedMinutes.trim()
      const act = drawerTopic.actualMinutes.trim()
      const updated = await progressService.updateTopicTracking(
        drawerTopic.id,
        {
          priority: drawerTopic.priority as TopicPriority,
          difficulty: drawerTopic.difficultyRating,
          estimated_minutes: est === '' ? null : Number(est),
          actual_minutes: act === '' ? null : Number(act),
        },
        token,
      )

      if (subjectTree) {
        setSubjectTree((prev) =>
          prev
            ? patchTopicInTree(prev, drawerTopic.id, (t) => ({
                ...t,
                priority: updated.priority,
                difficulty: updated.difficulty,
                difficulty_rating: updated.difficulty_rating,
                estimated_minutes: updated.estimated_minutes,
                actual_minutes: updated.actual_minutes,
              }))
            : prev,
        )
      }
      setDrawerMessage('Tracking details saved.')
    } catch (err) {
      setDrawerMessage(err instanceof Error ? err.message : 'Failed to save tracking details')
    } finally {
      setSavingTracking(false)
    }
  }

  const handleSaveNote = async () => {
    if (!drawerTopic) return
    setSavingNote(true)
    setDrawerMessage(null)
    try {
      const token = await getToken()
      await progressService.saveTopicNote(drawerTopic.id, noteContent, token)
      setDrawerMessage('Personal note saved.')
    } catch (err) {
      setDrawerMessage(err instanceof Error ? err.message : 'Failed to save note')
    } finally {
      setSavingNote(false)
    }
  }

  const handleRunAiAssist = async (mode: 'cheatsheet' | 'quiz') => {
    if (!drawerTopic) return
    setAiMode(mode)
    setAiLoading(true)
    setAiError(null)
    setAiRateLimited(false)
    try {
      const token = await getToken()
      const res = await progressService.generateTopicAssist(drawerTopic.id, mode, token)
      if (mode === 'cheatsheet') {
        setCheatsheetMd(res.cheatsheet_markdown || '')
      } else {
        setQuizQuestions(res.questions || [])
        setQuizAnswers({})
      }
    } catch (err) {
      setAiRateLimited(err instanceof ApiError && err.status === 429)
      setAiError(err instanceof Error ? err.message : 'AI assist failed')
    } finally {
      setAiLoading(false)
    }
  }

  const handleSaveCheatSheetToNotes = async () => {
    if (!drawerTopic || !cheatsheetMd) return
    setSavingNote(true)
    setDrawerMessage(null)
    try {
      const token = await getToken()
      const combined = noteContent.trim()
        ? `${noteContent.trim()}\n\n${cheatsheetMd}`
        : cheatsheetMd
      setNoteContent(combined)
      await progressService.saveTopicNote(drawerTopic.id, combined, token)
      setDrawerMessage('Cheat-sheet saved to personal notes.')
    } catch (err) {
      setAiError(err instanceof Error ? err.message : 'Failed to save cheat-sheet to notes')
    } finally {
      setSavingNote(false)
    }
  }

  const handleConfirmDeleteSubject = async () => {
    if (!deleteSubjectTarget) return
    const targetId = deleteSubjectTarget.subject_id
    setDeletingSubject(true)
    setError(null)
    try {
      const token = await getToken()
      await syllabusService.deleteSubject(targetId, token)
      invalidateCache('dashboard:', 'progress:', 'analytics:', 'planner:')
      const remaining = subjects.filter((s) => s.subject_id !== targetId)
      setSubjects(remaining)
      setCached('progress:subjects', remaining)
      if (selectedSubjectId === targetId) {
        const nextId = remaining[0]?.subject_id ?? ''
        setSelectedSubjectId(nextId)
        setSubjectTree(null)
        setUnitProgress([])
        setSearchParams(nextId ? { subjectId: nextId } : {}, { replace: true })
      }
      setDeleteSubjectTarget(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete subject')
    } finally {
      setDeletingSubject(false)
    }
  }

  const clearFilters = () => {
    setSearchInput('')
    setDebouncedQuery('')
    setFilterSubjectId('')
    setFilterStatus('')
    setFilterPriority('')
    setFilterDifficulty('')
    setSortBy('syllabus_order')
    setSearchOffset(0)
  }

  const unitProgressMap = useMemo(
    () => new Map(unitProgress.map((u) => [u.unit_id, u])),
    [unitProgress],
  )

  const renderTreeTopics = (topics: TopicTreeOut[], depth = 0) => {
    if (topics.length === 0) return null
    return (
      <ul
        className={
          depth > 0
            ? 'ml-6 mt-2 space-y-1.5 border-l border-[#E2E8F0] pl-3 dark:border-slate-800'
            : 'divide-y divide-[#E2E8F0] rounded-lg border border-[#E2E8F0] bg-white dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-900'
        }
      >
        {topics.map((topic) => {
          const isCompleted = topic.status === 'completed'
          const isBusy = busyTopicId === topic.id
          return (
            <li
              key={topic.id}
              className={
                depth > 0
                  ? 'rounded-lg border border-[#E2E8F0] bg-white px-3 py-2.5 transition-colors hover:bg-slate-50/80 dark:border-slate-800 dark:bg-slate-900 dark:hover:bg-slate-800/50'
                  : 'px-3.5 py-2.5 transition-colors hover:bg-slate-50/80 dark:hover:bg-slate-800/50'
              }
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex min-w-0 flex-1 items-start gap-2.5">
                  <input
                    type="checkbox"
                    checked={isCompleted}
                    disabled={isBusy}
                    onChange={() =>
                      void handleStatusChange(
                        topic.id,
                        isCompleted ? 'not_started' : 'completed',
                      )
                    }
                    aria-label={`Mark ${topic.title} completed`}
                    className="mt-1 h-4 w-4 shrink-0 rounded border-slate-300 text-[#0F172A] focus:ring-slate-900/20"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {topic.original_numbering && (
                        <span className="font-mono text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                          {topic.original_numbering}
                        </span>
                      )}
                      <span
                        className={`text-sm font-medium ${
                          isCompleted
                            ? 'text-[#64748B] line-through dark:text-slate-500'
                            : 'text-[#0F172A] dark:text-slate-100'
                        }`}
                      >
                        {topic.title}
                      </span>
                    </div>

                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      <Badge variant={getPriorityBadgeVariant(topic.priority)} className="capitalize">
                        {topic.priority}
                      </Badge>
                      {topic.difficulty_rating && (
                        <Badge variant="outline" className="tabular-nums">
                          Diff {topic.difficulty_rating}/5
                        </Badge>
                      )}
                      {topic.estimated_minutes !== null && topic.estimated_minutes !== undefined && (
                        <span className="inline-flex items-center gap-1 text-[11px] tabular-nums text-[#64748B] dark:text-slate-400">
                          <Clock className="h-3 w-3" strokeWidth={1.75} />
                          {topic.estimated_minutes}m
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  <Badge variant={getStatusBadgeVariant(topic.status)} className="hidden sm:inline-flex capitalize">
                    {topic.status.replace(/_/g, ' ')}
                  </Badge>
                  <Select
                    value={topic.status}
                    disabled={isBusy}
                    onChange={(e) =>
                      void handleStatusChange(topic.id, e.target.value as TopicStatus)
                    }
                    aria-label={`Status for ${topic.title}`}
                    className="h-8"
                  >
                    <option value="not_started">Not Started</option>
                    <option value="in_progress">In Progress</option>
                    <option value="completed">Completed</option>
                    <option value="needs_revision">Needs Revision</option>
                  </Select>

                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() =>
                      startTopicFocus({
                        id: topic.id,
                        title: topic.title,
                        subjectName: subjectTree?.name ?? null,
                      })
                    }
                    title="Start focus timer"
                    aria-label={`Focus on ${topic.title}`}
                    className="h-7 w-7 text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
                  >
                    <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => void openDrawer(topic)}>
                    <FileText className="h-3.5 w-3.5" strokeWidth={1.75} />
                    Notes
                  </Button>
                </div>
              </div>

              {topic.subtopics.length > 0 && renderTreeTopics(topic.subtopics, depth + 1)}
            </li>
          );
        })}
      </ul>
    );
  }

  if (loadingSubjects) {
    return (
      <div className="space-y-5" aria-busy="true" aria-label="Loading syllabus">
        <div className="space-y-2">
          <Skeleton className="h-7 w-40" />
          <Skeleton className="h-4 w-72" />
        </div>
        <Skeleton className="h-12 w-full rounded-xl" />
        <div className="flex gap-2">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-9 w-36 rounded-lg" />
          ))}
        </div>
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="space-y-3 rounded-xl border border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <Skeleton className="h-5 w-48" />
              <Skeleton className="h-3.5 w-full" />
              <Skeleton className="h-3.5 w-5/6" />
            </div>
          ))}
        </div>
        <ColdStartNotice active={loadingSubjects} />
      </div>
    )
  }

  if (subjects.length === 0) {
    return (
      <div className="space-y-6">
        <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
          My Syllabus
        </h1>
        <Card className="border-dashed">
          <CardContent className="px-6 py-14 text-center">
            <BookOpen className="mx-auto h-8 w-8 text-[#64748B]" strokeWidth={1.75} />
            <h2 className="mt-4 text-base font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
              No subjects available yet
            </h2>
            <p className="mx-auto mt-1 max-w-md text-xs text-[#64748B] dark:text-slate-400">
              Upload and confirm a syllabus document first to track your units and topics here.
            </p>
            <Link to="/documents" className="mt-5 inline-flex">
              <Button size="sm">
                <Upload className="h-4 w-4" strokeWidth={1.75} />
                Go to Documents
              </Button>
            </Link>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
            My Syllabus
          </h1>
          <p className="mt-0.5 text-sm text-[#64748B] dark:text-slate-400">
            Track topic completion, update study metadata, take notes, and search across syllabi.
          </p>
        </div>
        <Link to="/documents">
          <Button variant="outline" size="sm">
            <Upload className="h-4 w-4" strokeWidth={1.75} />
            Upload Syllabus
          </Button>
        </Link>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            <span>{error}</span>
          </div>
          <Button variant="outline" size="sm" onClick={() => void loadSubjects()}>
            <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
            Retry
          </Button>
        </div>
      )}

      {/* Search & Filter Toolbar */}
      <Card>
        <CardContent className="space-y-3 p-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative min-w-[220px] flex-1">
              <Search
                className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#64748B]"
                strokeWidth={1.75}
              />
              <Input
                ref={searchInputRef}
                type="search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search subjects, units, chapters, topics, or notes..."
                className="pl-9"
              />
            </div>

            {isSearchActive && (
              <Button variant="outline" size="sm" onClick={clearFilters}>
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
                Clear Filters
              </Button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-[#64748B]" strokeWidth={1.75} />
            <Select
              value={filterSubjectId}
              onChange={(e) => {
                setFilterSubjectId(e.target.value)
                setSearchOffset(0)
              }}
              className="h-8"
            >
              <option value="">All Subjects</option>
              {subjects.map((s) => (
                <option key={s.subject_id} value={s.subject_id}>
                  {s.subject_name}
                </option>
              ))}
            </Select>

            <Select
              value={filterStatus}
              onChange={(e) => {
                setFilterStatus(e.target.value)
                setSearchOffset(0)
              }}
              className="h-8"
            >
              <option value="">All Statuses</option>
              <option value="not_started">Not Started</option>
              <option value="in_progress">In Progress</option>
              <option value="completed">Completed</option>
              <option value="needs_revision">Needs Revision</option>
            </Select>

            <Select
              value={filterPriority}
              onChange={(e) => {
                setFilterPriority(e.target.value)
                setSearchOffset(0)
              }}
              className="h-8"
            >
              <option value="">All Priorities</option>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </Select>

            <Select
              value={filterDifficulty}
              onChange={(e) => {
                setFilterDifficulty(e.target.value)
                setSearchOffset(0)
              }}
              className="h-8"
            >
              <option value="">All Difficulties</option>
              {[1, 2, 3, 4, 5].map((d) => (
                <option key={d} value={String(d)}>
                  Difficulty {d}
                </option>
              ))}
            </Select>

            <Select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value as SearchSort)
                setSearchOffset(0)
              }}
              className="h-8"
            >
              <option value="syllabus_order">Sort: Syllabus Order</option>
              <option value="alphabetical">Sort: Alphabetical</option>
              <option value="recently_updated">Sort: Recently Updated</option>
              <option value="priority">Sort: Priority</option>
              <option value="status">Sort: Status</option>
            </Select>
          </div>
        </CardContent>
      </Card>

      {/* Search Results OR Subject Tree */}
      {isSearchActive ? (
        <Card>
          <CardHeader className="border-b border-[#E2E8F0] py-3.5 dark:border-slate-800">
            <CardTitle className="tabular-nums">
              {searching
                ? 'Searching...'
                : `${searchResult?.total ?? 0} matching ${
                    (searchResult?.total ?? 0) === 1 ? 'topic' : 'topics'
                  }`}
            </CardTitle>
          </CardHeader>

          {searching ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-4 w-4 animate-spin text-[#64748B]" strokeWidth={1.75} />
            </div>
          ) : !searchResult || searchResult.items.length === 0 ? (
            <div className="px-6 py-12 text-center text-xs text-[#64748B] dark:text-slate-400">
              No topics match your current search or filters.
            </div>
          ) : (
            <>
              <ul className="divide-y divide-[#E2E8F0] dark:divide-slate-800">
                {searchResult.items.map((item: SearchTopicItem) => {
                  const isCompleted = item.status === 'completed'
                  return (
                    <li
                      key={item.id}
                      className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                    >
                      <div className="flex min-w-0 flex-1 items-start gap-2.5">
                        <input
                          type="checkbox"
                          checked={isCompleted}
                          disabled={busyTopicId === item.id}
                          onChange={() =>
                            void handleStatusChange(
                              item.id,
                              isCompleted ? 'not_started' : 'completed',
                            )
                          }
                          className="mt-1 h-4 w-4 shrink-0 rounded border-slate-300 text-[#0F172A]"
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-medium text-[#0F172A] dark:text-slate-100">
                            {item.title}
                          </p>
                          <p className="text-xs text-[#64748B] dark:text-slate-400">
                            {item.subject_name} · {item.unit_name}
                            {item.chapter_name ? ` · ${item.chapter_name}` : ''}
                          </p>
                          {item.note_snippet && (
                            <p className="mt-1 truncate text-xs text-[#64748B] dark:text-slate-300">
                              Note: {item.note_snippet}
                            </p>
                          )}
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-2">
                        <Select
                          value={item.status}
                          disabled={busyTopicId === item.id}
                          onChange={(e) =>
                            void handleStatusChange(item.id, e.target.value as TopicStatus)
                          }
                          className="h-8"
                        >
                          <option value="not_started">Not Started</option>
                          <option value="in_progress">In Progress</option>
                          <option value="completed">Completed</option>
                          <option value="needs_revision">Needs Revision</option>
                        </Select>
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() =>
                            startTopicFocus({
                              id: item.id,
                              title: item.title,
                              subjectName: item.subject_name,
                            })
                          }
                          title="Start focus timer"
                          aria-label={`Focus on ${item.title}`}
                          className="h-7 w-7 text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
                        >
                          <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
                        </Button>
                        <Button variant="outline" size="sm" onClick={() => void openDrawer(item)}>
                          <FileText className="h-3.5 w-3.5" strokeWidth={1.75} />
                          Notes
                        </Button>
                      </div>
                    </li>
                  )
                })}
              </ul>

              {searchResult.total > PAGE_SIZE && (
                <div className="flex items-center justify-between border-t border-[#E2E8F0] px-5 py-3 text-xs tabular-nums text-[#64748B] dark:border-slate-800 dark:text-slate-400">
                  <span>
                    Showing {searchOffset + 1}–
                    {Math.min(searchOffset + PAGE_SIZE, searchResult.total)} of {searchResult.total}
                  </span>
                  <div className="flex gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={searchOffset === 0}
                      onClick={() => setSearchOffset((o) => Math.max(0, o - PAGE_SIZE))}
                    >
                      Previous
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={searchOffset + PAGE_SIZE >= searchResult.total}
                      onClick={() => setSearchOffset((o) => o + PAGE_SIZE)}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </Card>
      ) : (
        <>
          {/* Subject Selector Pills + Delete Subject */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-2">
              {subjects.map((subj) => {
                const active = subj.subject_id === selectedSubjectId
                return (
                  <button
                    key={subj.subject_id}
                    type="button"
                    onClick={() => {
                      setSelectedSubjectId(subj.subject_id)
                      setSearchParams({ subjectId: subj.subject_id }, { replace: true })
                    }}
                    className={`inline-flex min-h-[40px] md:min-h-0 items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                      active
                        ? 'border-[#0F172A] bg-[#0F172A] text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900'
                        : 'border-[#E2E8F0] bg-white text-[#0F172A] hover:bg-slate-50/80 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800'
                    }`}
                  >
                    <span className="max-w-[200px] truncate">{subj.subject_name}</span>
                    <span className="tabular-nums opacity-80">
                      {subj.completion_percentage.toFixed(1)}%
                    </span>
                  </button>
                )
              })}
            </div>
            {selectedSubjectId && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  const current = subjects.find((s) => s.subject_id === selectedSubjectId) ?? null
                  setDeleteSubjectTarget(current)
                }}
                className="min-h-[40px] md:min-h-0 shrink-0 text-red-600 hover:bg-red-50 hover:text-red-700 dark:text-red-400 dark:hover:bg-red-950/40"
              >
                <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                Delete Subject
              </Button>
            )}
          </div>

          {loadingTree ? (
            <div className="space-y-3" aria-busy="true">
              {[1, 2, 3].map((i) => (
                <div
                  key={i}
                  className="space-y-3 rounded-xl border border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
                >
                  <Skeleton className="h-5 w-48" />
                  <Skeleton className="h-3.5 w-full" />
                  <Skeleton className="h-3.5 w-4/5" />
                </div>
              ))}
              <ColdStartNotice active={loadingTree} />
            </div>
          ) : !subjectTree || subjectTree.units.length === 0 ? (
            <Card>
              <CardContent className="p-10 text-center text-xs text-[#64748B] dark:text-slate-400">
                No units found for this subject.
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-4">
              {subjectTree.units.map((unit: UnitTreeOut) => {
                const uProg = unitProgressMap.get(unit.id)
                const isCollapsed = collapsedUnits.has(unit.id)
                const pct = uProg?.completion_percentage ?? 0
                const completedCount = uProg?.completed_topics ?? 0
                const totalCount = uProg?.total_topics ?? 0

                return (
                  <Card key={unit.id}>
                    <CardContent className="p-4">
                      <button
                        type="button"
                        onClick={() =>
                          setCollapsedUnits((prev) => {
                            const next = new Set(prev)
                            if (next.has(unit.id)) next.delete(unit.id)
                            else next.add(unit.id)
                            return next
                          })
                        }
                        className="flex w-full items-center justify-between gap-4 text-left"
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          {isCollapsed ? (
                            <ChevronRight className="h-4 w-4 shrink-0 text-[#64748B]" strokeWidth={1.75} />
                          ) : (
                            <ChevronDown className="h-4 w-4 shrink-0 text-[#64748B]" strokeWidth={1.75} />
                          )}
                          <span className="text-xs font-semibold uppercase tracking-wide text-[#64748B] dark:text-slate-400">
                            Unit {unit.unit_number}
                          </span>
                          <span className="truncate text-sm font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
                            {unit.title}
                          </span>
                        </div>

                        <div className="flex shrink-0 items-center gap-3">
                          <span className="text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                            {completedCount} / {totalCount}
                          </span>
                          <div className="hidden h-1.5 w-24 overflow-hidden rounded-full bg-[#F1F5F9] dark:bg-slate-800 sm:block">
                            <div
                              className="h-full bg-[#0F172A] transition-all duration-300 dark:bg-slate-100"
                              style={{ width: `${Math.min(100, pct)}%` }}
                            />
                          </div>
                          <span className="w-12 text-right text-xs font-semibold tabular-nums text-[#0F172A] dark:text-slate-50">
                            {pct.toFixed(1)}%
                          </span>
                        </div>
                      </button>

                      {!isCollapsed && (
                        <div className="mt-4 space-y-4">
                          {renderTreeTopics(unit.topics)}

                          {unit.chapters.map((chapter: ChapterTreeOut) => (
                            <div
                              key={chapter.id}
                              className="rounded-lg border border-[#E2E8F0] bg-[#FAFAFA] p-3 dark:border-slate-800 dark:bg-slate-950/40"
                            >
                              <h3 className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-[#64748B] dark:text-slate-400">
                                Chapter {chapter.chapter_number}: {chapter.title}
                              </h3>
                              {renderTreeTopics(chapter.topics)}
                            </div>
                          ))}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                )
              })}
            </div>
          )}
        </>
      )}

      {/* Topic Detail Sheet Drawer */}
      <Sheet open={drawerTopic !== null} onOpenChange={(open) => !open && setDrawerTopic(null)}>
        <SheetContent side="right" className="p-0">
          <SheetHeader>
            <SheetTitle className="truncate pr-6">{drawerTopic?.title}</SheetTitle>
          </SheetHeader>

          {drawerTopic && (
            <div className="flex-1 space-y-5 overflow-y-auto p-5">
              {drawerMessage && (
                <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200">
                  <Check className="h-3.5 w-3.5" strokeWidth={1.75} />
                  <span>{drawerMessage}</span>
                </div>
              )}

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs uppercase tracking-wide text-[#64748B]">
                    Study Tracking
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                        Priority
                      </label>
                      <Select
                        value={drawerTopic.priority}
                        onChange={(e) =>
                          setDrawerTopic((prev) =>
                            prev ? { ...prev, priority: e.target.value } : prev,
                          )
                        }
                        className="mt-1 w-full"
                      >
                        <option value="low">Low</option>
                        <option value="medium">Medium</option>
                        <option value="high">High</option>
                      </Select>
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                        Difficulty (1–5)
                      </label>
                      <Select
                        value={drawerTopic.difficultyRating}
                        onChange={(e) =>
                          setDrawerTopic((prev) =>
                            prev ? { ...prev, difficultyRating: Number(e.target.value) } : prev,
                          )
                        }
                        className="mt-1 w-full"
                      >
                        {[1, 2, 3, 4, 5].map((n) => (
                          <option key={n} value={n}>
                            {n} / 5
                          </option>
                        ))}
                      </Select>
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                        Estimated Minutes
                      </label>
                      <Input
                        type="number"
                        min={0}
                        value={drawerTopic.estimatedMinutes}
                        onChange={(e) =>
                          setDrawerTopic((prev) =>
                            prev ? { ...prev, estimatedMinutes: e.target.value } : prev,
                          )
                        }
                        placeholder="e.g. 60"
                        className="mt-1 tabular-nums"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-[#0F172A] dark:text-slate-300">
                        Actual Minutes
                      </label>
                      <Input
                        type="number"
                        min={0}
                        value={drawerTopic.actualMinutes}
                        onChange={(e) =>
                          setDrawerTopic((prev) =>
                            prev ? { ...prev, actualMinutes: e.target.value } : prev,
                          )
                        }
                        placeholder="e.g. 45"
                        className="mt-1 tabular-nums"
                      />
                    </div>
                  </div>

                  <div className="flex justify-end pt-1">
                    <Button size="sm" disabled={savingTracking} onClick={() => void handleSaveTracking()}>
                      {savingTracking && <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />}
                      Save Tracking
                    </Button>
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle className="flex items-center gap-1.5 text-xs uppercase tracking-wide text-[#64748B]">
                      <Sparkles className="h-3.5 w-3.5" strokeWidth={1.75} />
                      AI Study Assist
                    </CardTitle>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant={aiMode === 'cheatsheet' ? 'default' : 'outline'}
                      size="sm"
                      disabled={aiLoading}
                      onClick={() => void handleRunAiAssist('cheatsheet')}
                    >
                      {aiLoading && aiMode === 'cheatsheet' && (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                      )}
                      Generate Cheat-Sheet
                    </Button>
                    <Button
                      variant={aiMode === 'quiz' ? 'default' : 'outline'}
                      size="sm"
                      disabled={aiLoading}
                      onClick={() => void handleRunAiAssist('quiz')}
                    >
                      {aiLoading && aiMode === 'quiz' && (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                      )}
                      5-Question Self-Test
                    </Button>
                  </div>

                  {aiError && (
                    <p
                      className={`rounded-md border px-3 py-2 text-xs ${
                        aiRateLimited
                          ? 'border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200'
                          : 'border-red-200 bg-red-50 text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300'
                      }`}
                    >
                      {aiError}
                    </p>
                  )}

                  {aiMode === 'cheatsheet' && cheatsheetMd && !aiLoading && (
                    <div className="space-y-2.5">
                      <pre className="max-h-64 overflow-y-auto whitespace-pre-wrap rounded-md border border-slate-200 bg-[#FAFAFA] p-3 font-sans text-xs leading-relaxed text-slate-800 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200">
                        {cheatsheetMd}
                      </pre>
                      <div className="flex justify-end">
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={savingNote}
                          onClick={() => void handleSaveCheatSheetToNotes()}
                          className="min-w-[136px]"
                        >
                          {savingNote && (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                          )}
                          Save to My Notes
                        </Button>
                      </div>
                    </div>
                  )}

                  {aiMode === 'quiz' && quizQuestions.length > 0 && !aiLoading && (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                        <span>
                          Answered {Object.keys(quizAnswers).length}/{quizQuestions.length}
                        </span>
                        <span>
                          Score:{' '}
                          {
                            quizQuestions.filter(
                              (q, idx) => quizAnswers[idx] === q.correct_index,
                            ).length
                          }
                          /{quizQuestions.length}
                        </span>
                      </div>
                      {quizQuestions.map((q, qIdx) => {
                        const chosen = quizAnswers[qIdx]
                        const hasAnswered = chosen !== undefined
                        return (
                          <div
                            key={qIdx}
                            className="space-y-2 rounded-md border border-slate-200 bg-[#FAFAFA] p-3 dark:border-slate-800 dark:bg-slate-950"
                          >
                            <p className="text-xs font-medium text-slate-900 dark:text-slate-100">
                              {qIdx + 1}. {q.question}
                            </p>
                            <div className="space-y-1">
                              {q.options.map((opt, oIdx) => {
                                const isChosen = chosen === oIdx
                                const isCorrect = oIdx === q.correct_index
                                let optCls =
                                  'border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300'
                                if (hasAnswered) {
                                  if (isCorrect) {
                                    optCls =
                                      'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-200'
                                  } else if (isChosen) {
                                    optCls =
                                      'border-red-300 bg-red-50 text-red-900 dark:border-red-800 dark:bg-red-950/50 dark:text-red-200'
                                  }
                                }
                                return (
                                  <button
                                    key={oIdx}
                                    type="button"
                                    disabled={hasAnswered}
                                    onClick={() =>
                                      setQuizAnswers((prev) => ({ ...prev, [qIdx]: oIdx }))
                                    }
                                    className={`w-full rounded border px-2.5 py-1.5 text-left text-xs transition-colors ${optCls}`}
                                  >
                                    {opt}
                                  </button>
                                )
                              })}
                            </div>
                            {hasAnswered && (
                              <p className="text-[11px] text-slate-600 dark:text-slate-400">
                                {q.explanation}
                              </p>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs uppercase tracking-wide text-[#64748B]">
                    Personal Notes
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {loadingDrawer ? (
                    <div className="h-28 animate-pulse rounded-lg bg-slate-100 dark:bg-slate-800" />
                  ) : (
                    <>
                      <Textarea
                        rows={5}
                        value={noteContent}
                        onChange={(e) => setNoteContent(e.target.value)}
                        placeholder="Write formulas, key definitions, or exam reminders..."
                      />
                      <div className="flex justify-end">
                        <Button size="sm" disabled={savingNote} onClick={() => void handleSaveNote()}>
                          {savingNote && <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />}
                          Save Note
                        </Button>
                      </div>
                    </>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs uppercase tracking-wide text-[#64748B]">
                    Timestamps & Status History
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid grid-cols-2 gap-2 text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                    <div>
                      <span className="font-medium text-[#0F172A] dark:text-slate-200">Started:</span>{' '}
                      {formatDateTime(drawerTopic.startedAt)}
                    </div>
                    <div>
                      <span className="font-medium text-[#0F172A] dark:text-slate-200">Completed:</span>{' '}
                      {formatDateTime(drawerTopic.completedAt)}
                    </div>
                    {drawerTopic.sourcePage !== null && (
                      <div>
                        <span className="font-medium text-[#0F172A] dark:text-slate-200">Source:</span>{' '}
                        p. {drawerTopic.sourcePage}
                      </div>
                    )}
                  </div>

                  {loadingDrawer ? (
                    <div className="h-16 animate-pulse rounded bg-slate-100 dark:bg-slate-800" />
                  ) : history.length === 0 ? (
                    <p className="text-xs text-[#64748B] dark:text-slate-400">
                      No status transitions recorded yet.
                    </p>
                  ) : (
                    <ul className="divide-y divide-[#E2E8F0] border-t border-[#E2E8F0] pt-1 dark:divide-slate-800 dark:border-slate-800">
                      {history.map((h) => (
                        <li
                          key={h.id}
                          className="flex items-center justify-between py-2 text-xs tabular-nums text-[#64748B] dark:text-slate-400"
                        >
                          <span>
                            {h.previous_status ? `${h.previous_status.replace(/_/g, ' ')} → ` : ''}
                            <span className="font-medium text-[#0F172A] dark:text-slate-100">
                              {h.new_status.replace(/_/g, ' ')}
                            </span>
                          </span>
                          <span>{formatDateTime(h.changed_at)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </div>
          )}
        </SheetContent>
      </Sheet>

      {/* Delete Subject Confirmation Dialog */}
      <Dialog
        open={deleteSubjectTarget !== null}
        onOpenChange={(open) => {
          if (!open && !deletingSubject) setDeleteSubjectTarget(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete subject?</DialogTitle>
            <DialogDescription>
              This permanently deletes{' '}
              <span className="font-medium text-[#0F172A] dark:text-slate-100">
                {deleteSubjectTarget?.subject_name}
              </span>{' '}
              along with all of its units, chapters, topics, notes, and progress records. This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              disabled={deletingSubject}
              onClick={() => setDeleteSubjectTarget(null)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={deletingSubject}
              onClick={() => void handleConfirmDeleteSubject()}
            >
              {deletingSubject && (
                <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
              )}
              Delete Subject
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
