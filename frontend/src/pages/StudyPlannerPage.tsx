import { useCallback, useEffect, useMemo, useState } from 'react'
import { useAuth } from "@clerk/react"
import {
  AlertCircle,
  AlertTriangle,
  Calendar,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  Loader2,
  Play,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { plannerService } from '../services/planner'
import { progressService } from '../services/progress'
import { settingsService } from '../services/settings'
import type {
  ExamDateOut,
  GeneratePlanResponse,
  StudySessionOut,
} from '../types/planner'
import type { SearchTopicItem, SubjectProgressOut } from '../types/progress'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { ColdStartNotice } from '../components/ui/ColdStartNotice'
import { Skeleton } from '../components/ui/skeleton'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../components/ui/dialog'
import { Input, Select } from '../components/ui/input'
import { useFocusTimer } from '../contexts/FocusTimerContext'

type ViewMode = 'daily' | 'weekly'

function toIsoDate(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function addDays(iso: string, delta: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  const dt = new Date(y, m - 1, d + delta)
  return toIsoDate(dt)
}

function getWeekBounds(anchorIso: string): { start: string; end: string; days: string[] } {
  const [y, m, d] = anchorIso.split('-').map(Number)
  const dt = new Date(y, m - 1, d)
  const dayOfWeek = dt.getDay()
  const mondayOffset = dayOfWeek === 0 ? -6 : 1 - dayOfWeek
  const start = addDays(anchorIso, mondayOffset)
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i))
  return { start, end: days[6], days }
}

function formatDisplayDate(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  const dt = new Date(y, m - 1, d)
  return dt.toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  })
}

function getSessionStatusVariant(
  status: string,
): 'success' | 'info' | 'secondary' | 'warning' {
  switch (status) {
    case 'completed':
      return 'success'
    case 'in_progress':
      return 'info'
    case 'skipped':
      return 'secondary'
    default:
      return 'warning'
  }
}

function formatStatusLabel(status: string): string {
  return status.replace('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function StudyPlannerPage() {
  const { getToken } = useAuth()
  const { startTopicFocus } = useFocusTimer()
  const todayIso = useMemo(() => toIsoDate(new Date()), [])

  const [viewMode, setViewMode] = useState<ViewMode>('weekly')
  const [anchorDate, setAnchorDate] = useState<string>(todayIso)

  const [sessions, setSessions] = useState<StudySessionOut[]>([])
  const [overdueSessions, setOverdueSessions] = useState<StudySessionOut[]>([])
  const [exams, setExams] = useState<ExamDateOut[]>([])
  const [subjects, setSubjects] = useState<SubjectProgressOut[]>([])
  const [topics, setTopics] = useState<SearchTopicItem[]>([])

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [mutating, setMutating] = useState(false)
  const [banner, setBanner] = useState<string | null>(null)

  // Add Session Modal
  const [addSessionOpen, setAddSessionOpen] = useState(false)
  const [sessionTopicId, setSessionTopicId] = useState('')
  const [sessionTitle, setSessionTitle] = useState('')
  const [sessionDate, setSessionDate] = useState(todayIso)
  const [sessionMinutes, setSessionMinutes] = useState('45')

  // Generate Plan Modal
  const [generateOpen, setGenerateOpen] = useState(false)
  const [planTitle, setPlanTitle] = useState('Study Sprint')
  const [planSubjectIds, setPlanSubjectIds] = useState<string[]>([])
  const [planStartDate, setPlanStartDate] = useState(todayIso)
  const [planEndDate, setPlanEndDate] = useState(() => addDays(todayIso, 14))
  const [planDailyHours, setPlanDailyHours] = useState('2.5')
  const [defaultDailyHours, setDefaultDailyHours] = useState('2.5')
  const [defaultTopicMinutes, setDefaultTopicMinutes] = useState('45')
  const [planIncludeRevision, setPlanIncludeRevision] = useState(true)
  const [generateResult, setGenerateResult] = useState<GeneratePlanResponse | null>(null)

  // Complete Session Modal
  const [completeTarget, setCompleteTarget] = useState<StudySessionOut | null>(null)
  const [actualMinutesInput, setActualMinutesInput] = useState('')

  // Delete Session Confirmation
  const [deleteSessionTarget, setDeleteSessionTarget] = useState<StudySessionOut | null>(null)

  // Add Exam Modal
  const [addExamOpen, setAddExamOpen] = useState(false)
  const [examSubjectId, setExamSubjectId] = useState('')
  const [examTitle, setExamTitle] = useState('')
  const [examDateInput, setExamDateInput] = useState(() => addDays(todayIso, 14))
  const [examType, setExamType] = useState('midterm')

  const dateRange = useMemo(() => {
    if (viewMode === 'daily') {
      return { start: anchorDate, end: anchorDate, days: [anchorDate] }
    }
    return getWeekBounds(anchorDate)
  }, [viewMode, anchorDate])

  const loadPlannerData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const token = await getToken()
      const [sessList, overdueList, examList, subjList, searchRes, profile] =
        await Promise.all([
          plannerService.listSessions(
            { start_date: dateRange.start, end_date: dateRange.end },
            token,
          ),
          plannerService.listSessions({ overdue_only: true }, token),
          plannerService.listExams(token),
          progressService.getSubjectProgress(token),
          progressService.searchTopics({ limit: 200 }, token),
          settingsService.getProfile(token).catch(() => null),
        ])
      if (profile) {
        const hrs = String(profile.default_daily_hours ?? 2.0)
        const mins = String(profile.default_topic_minutes ?? 45)
        setDefaultDailyHours(hrs)
        setDefaultTopicMinutes(mins)
        setPlanDailyHours(hrs)
        setSessionMinutes(mins)
      }
      setSessions(sessList)
      setOverdueSessions(overdueList)
      setExams(examList)
      setSubjects(subjList)
      setTopics(searchRes.items)
      if (subjList.length > 0 && !examSubjectId) {
        setExamSubjectId(subjList[0].subject_id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load study planner')
    } finally {
      setLoading(false)
    }
  }, [getToken, dateRange.start, dateRange.end, examSubjectId])

  useEffect(() => {
    void loadPlannerData()
  }, [loadPlannerData])

  const navigateDate = (direction: -1 | 1) => {
    const step = viewMode === 'daily' ? 1 : 7
    setAnchorDate((prev) => addDays(prev, direction * step))
  }

  const handleCreateSession = async () => {
    if (!sessionDate || !sessionMinutes) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await plannerService.createSession(
        {
          topic_id: sessionTopicId || null,
          title: sessionTitle.trim() || null,
          scheduled_date: sessionDate,
          planned_minutes: Number(sessionMinutes) || 45,
        },
        token,
      )
      setAddSessionOpen(false)
      setSessionTitle('')
      setSessionTopicId('')
      setBanner('Study session scheduled.')
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create study session')
    } finally {
      setMutating(false)
    }
  }

  const handleGeneratePlan = async () => {
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      const res = await plannerService.generatePlan(
        {
          title: planTitle.trim() || 'Study Plan',
          subject_ids: planSubjectIds.length > 0 ? planSubjectIds : null,
          start_date: planStartDate,
          end_date: planEndDate,
          daily_hours_target: Number(planDailyHours) || 2.0,
          include_needs_revision: planIncludeRevision,
        },
        token,
      )
      setGenerateResult(res)
      setGenerateOpen(false)
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate study plan')
    } finally {
      setMutating(false)
    }
  }

  const handleCompleteSession = async () => {
    if (!completeTarget) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      const mins =
        actualMinutesInput.trim() === ''
          ? null
          : Math.max(0, Number(actualMinutesInput))
      await plannerService.completeSession(completeTarget.id, mins, token)
      setCompleteTarget(null)
      setActualMinutesInput('')
      setBanner('Session completed and study time logged.')
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to complete session')
    } finally {
      setMutating(false)
    }
  }

  const handleRescheduleToday = async (sessionId: string) => {
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await plannerService.updateSession(sessionId, { scheduled_date: todayIso }, token)
      setBanner('Session rescheduled to today.')
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reschedule session')
    } finally {
      setMutating(false)
    }
  }

  const handleDeleteSession = async () => {
    if (!deleteSessionTarget) return
    setMutating(true)
    try {
      const token = await getToken()
      await plannerService.deleteSession(deleteSessionTarget.id, token)
      setDeleteSessionTarget(null)
      setBanner('Study session deleted.')
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete session')
    } finally {
      setMutating(false)
    }
  }

  const handleCreateExam = async () => {
    if (!examSubjectId || !examTitle.trim() || !examDateInput) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await plannerService.createExam(
        {
          subject_id: examSubjectId,
          title: examTitle.trim(),
          exam_date: `${examDateInput}T09:00:00Z`,
          exam_type: examType,
        },
        token,
      )
      setAddExamOpen(false)
      setExamTitle('')
      setBanner('Exam date added.')
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add exam date')
    } finally {
      setMutating(false)
    }
  }

  const handleDeleteExam = async (examId: string) => {
    setMutating(true)
    try {
      const token = await getToken()
      await plannerService.deleteExam(examId, token)
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete exam')
    } finally {
      setMutating(false)
    }
  }

  const sessionsByDay = useMemo(() => {
    const map = new Map<string, StudySessionOut[]>()
    for (const day of dateRange.days) {
      map.set(day, [])
    }
    for (const s of sessions) {
      if (!s.scheduled_date) continue
      const list = map.get(s.scheduled_date)
      if (list) list.push(s)
    }
    return map
  }, [sessions, dateRange.days])

  const toggleSubjectFilter = (subjectId: string) => {
    setPlanSubjectIds((prev) =>
      prev.includes(subjectId)
        ? prev.filter((id) => id !== subjectId)
        : [...prev, subjectId],
    )
  }

  const handleCatchUp = async () => {
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      const res = await plannerService.catchUpSessions(token)
      setBanner(
        res.rescheduled_count > 0
          ? `Rescheduled ${res.rescheduled_count} overdue session${res.rescheduled_count === 1 ? '' : 's'} starting today.`
          : 'No overdue sessions to reschedule.',
      )
      await loadPlannerData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reschedule overdue sessions')
    } finally {
      setMutating(false)
    }
  }

  const handleExportIcs = async () => {
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await plannerService.exportIcs(token)
      setBanner('Downloaded syllabusflow_schedule.ics.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to export calendar')
    } finally {
      setMutating(false)
    }
  }

  const completedInWindow = useMemo(
    () => sessions.filter((s) => s.status === 'completed').length,
    [sessions],
  )
  const plannedMinutesInWindow = useMemo(
    () => sessions.reduce((acc, s) => acc + (s.planned_minutes || 0), 0),
    [sessions],
  )

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
            Study Planner
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Schedule study sessions, generate weighted exam plans, and track daily targets.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            onClick={() => void handleExportIcs()}
            disabled={mutating}
          >
            <Download className="h-4 w-4" strokeWidth={1.75} />
            Export .ics
          </Button>
          <Button
            variant="outline"
            onClick={() => {
              setSessionMinutes(defaultTopicMinutes)
              setAddSessionOpen(true)
            }}
          >
            <Plus className="h-4 w-4" strokeWidth={1.75} />
            Add Session
          </Button>
          <Button
            onClick={() => {
              setPlanDailyHours(defaultDailyHours)
              setGenerateOpen(true)
            }}
          >
            <Sparkles className="h-4 w-4" strokeWidth={1.75} />
            Generate Smart Schedule
          </Button>
        </div>
      </div>

      {/* Metric Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              In View
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {sessions.length}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Completed
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {completedInWindow}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Planned Time
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {plannedMinutesInWindow}m
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Overdue
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {overdueSessions.length}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Banners */}
      {banner && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            <span>{banner}</span>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setBanner(null)}
            className="h-7 px-2 text-xs text-emerald-700 dark:text-emerald-300"
          >
            Dismiss
          </Button>
        </div>
      )}

      {generateResult && (
        <Card className="border-slate-300 dark:border-slate-700">
          <CardContent className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                  Generated &ldquo;{generateResult.plan.title}&rdquo; with{' '}
                  <span className="tabular-nums">
                    {generateResult.sessions.length}
                  </span>{' '}
                  sessions
                </p>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                  {generateResult.estimated_completion_date
                    ? `Estimated completion: ${generateResult.estimated_completion_date}`
                    : 'No remaining uncompleted topics to schedule.'}
                </p>
                {generateResult.warning && (
                  <p className="mt-2 flex items-center gap-1.5 text-xs font-medium text-amber-700 dark:text-amber-300">
                    <AlertTriangle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
                    {generateResult.warning}
                  </p>
                )}
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setGenerateResult(null)}
                className="h-7 px-2 text-xs"
              >
                Dismiss
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          <span>{error}</span>
        </div>
      )}

      {/* Overdue Sessions Alert */}
      {overdueSessions.length > 0 && (
        <Card className="border-amber-200 dark:border-amber-900/60">
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <div className="flex items-center gap-2 text-amber-800 dark:text-amber-300">
              <AlertTriangle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
              <CardTitle className="text-sm font-semibold tabular-nums">
                {overdueSessions.length} Overdue Planned Session
                {overdueSessions.length === 1 ? '' : 's'}
              </CardTitle>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleCatchUp()}
              disabled={mutating}
              className="h-7 px-2.5 text-xs"
            >
              Catch Up Automatically
            </Button>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="divide-y divide-slate-200 dark:divide-slate-800">
              {overdueSessions.slice(0, 5).map((s) => (
                <div
                  key={s.id}
                  className="flex flex-col gap-2 py-2.5 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                      {s.topic_title || s.title || 'Study Session'}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                      Scheduled {s.scheduled_date}
                      {s.subject_name ? ` · ${s.subject_name}` : ''}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void handleRescheduleToday(s.id)}
                      disabled={mutating}
                      className="h-7 px-2.5 text-xs"
                    >
                      Move to Today
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => {
                        setCompleteTarget(s)
                        setActualMinutesInput(String(s.planned_minutes))
                      }}
                      disabled={mutating}
                      className="h-7 px-2.5 text-xs"
                    >
                      Complete
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-2.5 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center gap-1 rounded-md border border-slate-200 bg-[#FAFAFA] p-0.5 dark:border-slate-800 dark:bg-slate-950">
          <button
            type="button"
            onClick={() => setViewMode('daily')}
            className={`rounded px-3 py-1 text-xs font-medium transition-colors ${
              viewMode === 'daily'
                ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100'
            }`}
          >
            Daily
          </button>
          <button
            type="button"
            onClick={() => setViewMode('weekly')}
            className={`rounded px-3 py-1 text-xs font-medium transition-colors ${
              viewMode === 'weekly'
                ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100'
            }`}
          >
            Weekly
          </button>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="icon"
            onClick={() => navigateDate(-1)}
            aria-label="Previous"
            className="h-8 w-8"
          >
            <ChevronLeft className="h-4 w-4" strokeWidth={1.75} />
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setAnchorDate(todayIso)}
            className="h-8 px-2.5 text-xs"
          >
            Today
          </Button>
          <span className="min-w-[140px] text-center text-xs font-medium text-slate-700 dark:text-slate-300 tabular-nums">
            {viewMode === 'daily'
              ? formatDisplayDate(dateRange.start)
              : `${formatDisplayDate(dateRange.start)} – ${formatDisplayDate(dateRange.end)}`}
          </span>
          <Button
            variant="outline"
            size="icon"
            onClick={() => navigateDate(1)}
            aria-label="Next"
            className="h-8 w-8"
          >
            <ChevronRight className="h-4 w-4" strokeWidth={1.75} />
          </Button>
        </div>
      </div>

      {/* Main Grid: Schedule + Exam Dates */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Schedule Column */}
        <div className="space-y-4 lg:col-span-2">
          {loading ? (
            <div className="space-y-3" aria-busy="true" aria-label="Loading schedule">
              {[1, 2, 3].map((n) => (
                <div
                  key={n}
                  className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
                >
                  <div className="flex items-center justify-between">
                    <Skeleton className="h-4 w-32" />
                    <Skeleton className="h-4 w-16" />
                  </div>
                  <Skeleton className="h-10 w-full" />
                </div>
              ))}
              <ColdStartNotice active={loading} />
            </div>
          ) : (
            dateRange.days.map((day) => {
              const daySessions = sessionsByDay.get(day) ?? []
              const isToday = day === todayIso
              return (
                <Card
                  key={day}
                  className={isToday ? 'border-slate-400 dark:border-slate-600' : ''}
                >
                  <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-slate-200 px-4 py-2.5 dark:border-slate-800">
                    <div className="flex items-center gap-2">
                      <Calendar
                        className="h-4 w-4 text-slate-400"
                        strokeWidth={1.75}
                      />
                      <span className="text-sm font-medium text-slate-900 dark:text-slate-100 tabular-nums">
                        {formatDisplayDate(day)}
                      </span>
                      {isToday && <Badge variant="default">Today</Badge>}
                    </div>
                    <span className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                      {daySessions.length} session{daySessions.length === 1 ? '' : 's'}
                    </span>
                  </CardHeader>

                  {daySessions.length === 0 ? (
                    <div className="px-4 py-4 text-xs text-slate-500 dark:text-slate-400">
                      No sessions scheduled for this day.
                    </div>
                  ) : (
                    <div className="divide-y divide-slate-200 dark:divide-slate-800">
                      {daySessions.map((s) => (
                        <div
                          key={s.id}
                          className="flex flex-col gap-3 px-4 py-3 transition-colors hover:bg-slate-50/80 dark:hover:bg-slate-800/40 sm:flex-row sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                                {s.topic_title || s.title || 'Study Session'}
                              </p>
                              <Badge variant={getSessionStatusVariant(s.status)}>
                                {formatStatusLabel(s.status)}
                              </Badge>
                            </div>
                            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                              {s.subject_name && <span>{s.subject_name}</span>}
                              {s.unit_name && <span>· {s.unit_name}</span>}
                              <span className="inline-flex items-center gap-1 tabular-nums">
                                <Clock className="h-3.5 w-3.5" strokeWidth={1.75} />
                                {s.status === 'completed' && s.actual_minutes != null
                                  ? `${s.actual_minutes}m logged`
                                  : `${s.planned_minutes}m planned`}
                              </span>
                            </div>
                          </div>

                          <div className="flex shrink-0 items-center gap-1.5">
                            {s.topic_id && s.status !== 'completed' && (
                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() =>
                                  startTopicFocus({
                                    id: s.topic_id!,
                                    title: s.topic_title || s.title || 'Study Session',
                                    subjectName: s.subject_name,
                                  })
                                }
                                title="Start focus timer"
                                aria-label="Start focus timer"
                                className="h-7 w-7 text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
                              >
                                <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
                              </Button>
                            )}
                            {s.status !== 'completed' && (
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => {
                                  setCompleteTarget(s)
                                  setActualMinutesInput(String(s.planned_minutes))
                                }}
                                disabled={mutating}
                                className="h-7 px-2.5 text-xs"
                              >
                                <Check className="h-3.5 w-3.5" strokeWidth={1.75} />
                                Complete
                              </Button>
                            )}
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => setDeleteSessionTarget(s)}
                              aria-label="Delete session"
                              className="h-7 w-7 text-slate-400 hover:text-red-600 dark:hover:text-red-400"
                            >
                              <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              )
            })
          )}
        </div>

        {/* Exam Dates Panel */}
        <div className="space-y-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
              <CardTitle className="text-sm font-semibold">Upcoming Exams</CardTitle>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setAddExamOpen(true)}
                disabled={subjects.length === 0}
                className="h-7 px-2.5 text-xs"
              >
                <Plus className="h-3.5 w-3.5" strokeWidth={1.75} />
                Add Exam
              </Button>
            </CardHeader>
            <CardContent className="p-4">
              {exams.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  No exam dates added yet. Add exams so the schedule generator prioritizes urgent subjects.
                </p>
              ) : (
                <div className="divide-y divide-slate-200 dark:divide-slate-800">
                  {exams.map((ex) => (
                    <div
                      key={ex.id}
                      className="flex items-start justify-between gap-2 py-2.5 first:pt-0 last:pb-0"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                          {ex.title}
                        </p>
                        <p className="text-xs text-slate-500 dark:text-slate-400">
                          {ex.subject_name || 'Subject'} · {ex.exam_type}
                        </p>
                        <div className="mt-1.5 flex items-center gap-2">
                          <Badge
                            variant={
                              ex.days_remaining <= 7 ? 'destructive' : 'secondary'
                            }
                            className="tabular-nums"
                          >
                            {ex.days_remaining >= 0
                              ? `${ex.days_remaining}d left`
                              : 'Past'}
                          </Badge>
                          <span className="text-[11px] text-slate-400 tabular-nums">
                            {ex.exam_date.slice(0, 10)}
                          </span>
                        </div>
                      </div>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void handleDeleteExam(ex.id)}
                        aria-label="Delete exam"
                        className="h-7 w-7 text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <div className="rounded-lg border border-slate-200 bg-white p-3.5 text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
            Completing a study session logs your study time without automatically marking the syllabus topic as Completed.
          </div>
        </div>
      </div>

      {/* Add Session Dialog */}
      <Dialog open={addSessionOpen} onOpenChange={setAddSessionOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Schedule Study Session</DialogTitle>
            <DialogDescription>
              Assign a topic or custom title to a specific study date.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Topic (optional)
              </label>
              <Select
                value={sessionTopicId}
                onChange={(e) => setSessionTopicId(e.target.value)}
              >
                <option value="">Custom session (no specific topic)</option>
                {topics.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.subject_name} — {t.title}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Session Title
              </label>
              <Input
                type="text"
                value={sessionTitle}
                onChange={(e) => setSessionTitle(e.target.value)}
                placeholder="e.g., Practice problem set"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Date
                </label>
                <Input
                  type="date"
                  value={sessionDate}
                  onChange={(e) => setSessionDate(e.target.value)}
                  className="tabular-nums"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Planned Minutes
                </label>
                <Input
                  type="number"
                  min={5}
                  max={480}
                  value={sessionMinutes}
                  onChange={(e) => setSessionMinutes(e.target.value)}
                  className="tabular-nums"
                />
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAddSessionOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => void handleCreateSession()} disabled={mutating}>
              {mutating && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />}
              Schedule
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Generate Smart Schedule Dialog */}
      <Dialog open={generateOpen} onOpenChange={setGenerateOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Generate Smart Schedule</DialogTitle>
            <DialogDescription>
              Prioritizes topics by upcoming exams, priority, difficulty, and revision status.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Plan Title
              </label>
              <Input
                type="text"
                value={planTitle}
                onChange={(e) => setPlanTitle(e.target.value)}
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Start Date
                </label>
                <Input
                  type="date"
                  value={planStartDate}
                  onChange={(e) => setPlanStartDate(e.target.value)}
                  className="tabular-nums"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  End Date
                </label>
                <Input
                  type="date"
                  value={planEndDate}
                  onChange={(e) => setPlanEndDate(e.target.value)}
                  className="tabular-nums"
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Daily Study Target (hours)
              </label>
              <Input
                type="number"
                step="0.5"
                min={0.5}
                max={16}
                value={planDailyHours}
                onChange={(e) => setPlanDailyHours(e.target.value)}
                className="tabular-nums"
              />
            </div>
            {subjects.length > 0 && (
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Subjects (leave unselected for all)
                </label>
                <div className="flex flex-wrap gap-1.5">
                  {subjects.map((sub) => {
                    const active = planSubjectIds.includes(sub.subject_id)
                    return (
                      <button
                        key={sub.subject_id}
                        type="button"
                        onClick={() => toggleSubjectFilter(sub.subject_id)}
                        className={`rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                          active
                            ? 'border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900'
                            : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300'
                        }`}
                      >
                        {sub.subject_name}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
            <label className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
              <input
                type="checkbox"
                checked={planIncludeRevision}
                onChange={(e) => setPlanIncludeRevision(e.target.checked)}
                className="rounded border-slate-300 text-slate-900 focus:ring-slate-900"
              />
              Boost topics marked &ldquo;Needs Revision&rdquo;
            </label>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setGenerateOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => void handleGeneratePlan()} disabled={mutating}>
              {mutating && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />}
              Generate
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Complete Session Dialog */}
      <Dialog
        open={Boolean(completeTarget)}
        onOpenChange={(open) => {
          if (!open) setCompleteTarget(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Complete Study Session</DialogTitle>
            <DialogDescription>
              {completeTarget?.topic_title || completeTarget?.title || 'Study Session'}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Actual Study Time (minutes)
              </label>
              <Input
                type="number"
                min={0}
                max={720}
                value={actualMinutesInput}
                onChange={(e) => setActualMinutesInput(e.target.value)}
                className="tabular-nums"
              />
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Logging a session records study time only. Update topic completion manually in My Syllabus.
            </p>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCompleteTarget(null)}>
              Cancel
            </Button>
            <Button onClick={() => void handleCompleteSession()} disabled={mutating}>
              {mutating && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />}
              Mark Complete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Delete Session Confirmation Dialog */}
      <Dialog
        open={Boolean(deleteSessionTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteSessionTarget(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete Study Session?</DialogTitle>
            <DialogDescription>
              Remove &ldquo;
              {deleteSessionTarget?.topic_title ||
                deleteSessionTarget?.title ||
                'this session'}
              &rdquo; from your schedule?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setDeleteSessionTarget(null)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => void handleDeleteSession()}
              disabled={mutating}
            >
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Add Exam Dialog */}
      <Dialog open={addExamOpen} onOpenChange={setAddExamOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Add Exam Date</DialogTitle>
            <DialogDescription>
              Track upcoming exams to prioritize study sessions automatically.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Subject
              </label>
              <Select
                value={examSubjectId}
                onChange={(e) => setExamSubjectId(e.target.value)}
              >
                {subjects.map((sub) => (
                  <option key={sub.subject_id} value={sub.subject_id}>
                    {sub.subject_name}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Exam Title
              </label>
              <Input
                type="text"
                value={examTitle}
                onChange={(e) => setExamTitle(e.target.value)}
                placeholder="e.g., Midterm Exam"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Date
                </label>
                <Input
                  type="date"
                  value={examDateInput}
                  onChange={(e) => setExamDateInput(e.target.value)}
                  className="tabular-nums"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Type
                </label>
                <Select
                  value={examType}
                  onChange={(e) => setExamType(e.target.value)}
                >
                  <option value="quiz">Quiz</option>
                  <option value="midterm">Midterm</option>
                  <option value="final">Final</option>
                  <option value="practical">Practical</option>
                </Select>
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAddExamOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => void handleCreateExam()}
              disabled={mutating || !examTitle.trim()}
            >
              Add Exam
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
