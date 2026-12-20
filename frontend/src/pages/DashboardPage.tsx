import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from "@clerk/react"
import {
  AlertCircle,
  ArrowRight,
  BarChart3,
  BookOpen,
  CalendarDays,
  CheckCircle2,
  Clock,
  FileUp,
  RefreshCw,
  RotateCcw,
  Upload,
} from 'lucide-react'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { ColdStartNotice } from '../components/ui/ColdStartNotice'
import { Skeleton } from '../components/ui/skeleton'
import { getCached, setCached } from '../lib/swrCache'
import { apiFetch } from '../services/api'
import { plannerService } from '../services/planner'
import { progressService } from '../services/progress'
import { revisionsService } from '../services/revisions'
import type { ExamDateOut, RevisionDashboardOut, StudySessionOut } from '../types/planner'
import type { OverallProgressOut, SubjectProgressOut } from '../types/progress'

interface UserMeResponse {
  id: string
  full_name: string | null
  email: string | null
}

function formatShortDate(iso: string | null): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

function todayIsoDate(): string {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

interface DashboardBundle {
  user: UserMeResponse
  overview: OverallProgressOut
  subjects: SubjectProgressOut[]
  todaySessions: StudySessionOut[]
  overdueSessions: StudySessionOut[]
  upcomingExams: ExamDateOut[]
  revisionDash: RevisionDashboardOut
}

const DASHBOARD_CACHE_KEY = 'dashboard:bundle'

export function DashboardPage() {
  const { getToken } = useAuth()
  const initialCache = getCached<DashboardBundle>(DASHBOARD_CACHE_KEY)
  const [user, setUser] = useState<UserMeResponse | null>(initialCache?.user ?? null)
  const [overview, setOverview] = useState<OverallProgressOut | null>(initialCache?.overview ?? null)
  const [subjects, setSubjects] = useState<SubjectProgressOut[]>(initialCache?.subjects ?? [])
  const [todaySessions, setTodaySessions] = useState<StudySessionOut[]>(
    initialCache?.todaySessions ?? [],
  )
  const [overdueSessions, setOverdueSessions] = useState<StudySessionOut[]>(
    initialCache?.overdueSessions ?? [],
  )
  const [upcomingExams, setUpcomingExams] = useState<ExamDateOut[]>(
    initialCache?.upcomingExams ?? [],
  )
  const [revisionDash, setRevisionDash] = useState<RevisionDashboardOut | null>(
    initialCache?.revisionDash ?? null,
  )
  const [loading, setLoading] = useState(!initialCache)
  const [error, setError] = useState<string | null>(null)

  const loadDashboard = useCallback(async () => {
    if (!getCached<DashboardBundle>(DASHBOARD_CACHE_KEY)) {
      setLoading(true)
    }
    setError(null)
    try {
      const token = await getToken()
      const todayIso = todayIsoDate()
      const [meData, overviewData, subjectsData, todaySess, overdueSess, examsList, revData] =
        await Promise.all([
          apiFetch<UserMeResponse>('/auth/me', token),
          progressService.getOverallProgress(token),
          progressService.getSubjectProgress(token),
          plannerService.listSessions({ start_date: todayIso, end_date: todayIso }, token),
          plannerService.listSessions({ overdue_only: true }, token),
          plannerService.listExams(token),
          revisionsService.getRevisionDashboard(token),
        ])
      const nextExams = examsList.filter((e) => e.days_remaining >= 0).slice(0, 3)
      setUser(meData)
      setOverview(overviewData)
      setSubjects(subjectsData)
      setTodaySessions(todaySess)
      setOverdueSessions(overdueSess)
      setUpcomingExams(nextExams)
      setRevisionDash(revData)
      setCached<DashboardBundle>(DASHBOARD_CACHE_KEY, {
        user: meData,
        overview: overviewData,
        subjects: subjectsData,
        todaySessions: todaySess,
        overdueSessions: overdueSess,
        upcomingExams: nextExams,
        revisionDash: revData,
      })
    } catch (err) {
      if (!getCached<DashboardBundle>(DASHBOARD_CACHE_KEY)) {
        setError(err instanceof Error ? err.message : 'Failed to load dashboard progress')
      }
    } finally {
      setLoading(false)
    }
  }, [getToken])

  useEffect(() => {
    void loadDashboard()
  }, [loadDashboard])

  if (loading) {
    return (
      <div className="space-y-6" aria-busy="true" aria-label="Loading dashboard">
        <div className="space-y-2">
          <Skeleton className="h-7 w-48" />
          <Skeleton className="h-4 w-72" />
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div
              key={i}
              className="space-y-2.5 rounded-xl border border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <Skeleton className="h-3 w-24" />
              <Skeleton className="h-7 w-16" />
              <Skeleton className="h-3 w-32" />
            </div>
          ))}
        </div>
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-3 rounded-xl border border-[#E2E8F0] bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <Skeleton className="h-4 w-36" />
            {[1, 2, 3].map((i) => (
              <div key={i} className="space-y-1.5">
                <Skeleton className="h-3.5 w-3/4" />
                <Skeleton className="h-2 w-full rounded-full" />
              </div>
            ))}
          </div>
          <div className="space-y-3 rounded-xl border border-[#E2E8F0] bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <Skeleton className="h-4 w-32" />
            {[1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-10 w-full rounded-lg" />
            ))}
          </div>
        </div>
        <ColdStartNotice active={loading} />
      </div>
    )
  }

  if (error || !overview) {
    return (
      <div className="space-y-6">
        <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
          Dashboard
        </h1>
        <Card className="border-red-200 bg-red-50/60 dark:border-red-900/60 dark:bg-red-950/30">
          <CardContent className="flex flex-col justify-between gap-4 p-5 sm:flex-row sm:items-center">
            <div className="flex items-start gap-3">
              <AlertCircle
                className="mt-0.5 h-4 w-4 shrink-0 text-red-600 dark:text-red-400"
                strokeWidth={1.75}
              />
              <div>
                <h2 className="text-sm font-semibold text-red-900 dark:text-red-200">
                  Unable to load dashboard
                </h2>
                <p className="mt-0.5 text-xs text-red-700 dark:text-red-300">
                  {error || 'Unexpected response from server'}
                </p>
              </div>
            </div>
            <Button variant="outline" size="sm" onClick={() => void loadDashboard()}>
              <RefreshCw className="h-4 w-4" strokeWidth={1.75} />
              Retry
            </Button>
          </CardContent>
        </Card>
      </div>
    )
  }

  const displayName = user?.full_name || user?.email || 'Student'

  if (overview.total_subjects === 0) {
    return (
      <div className="space-y-6">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
            Welcome, {displayName}
          </h1>
          <p className="mt-1 text-sm text-[#64748B] dark:text-slate-400">
            Your workspace is ready for your course syllabi.
          </p>
        </div>

        <Card className="border-dashed">
          <CardContent className="px-6 py-14 text-center">
            <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg border border-[#E2E8F0] bg-[#F1F5F9] text-[#0F172A] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100">
              <FileUp className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <h2 className="mt-4 text-base font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
              No syllabus uploaded yet
            </h2>
            <p className="mx-auto mt-1.5 max-w-md text-xs text-[#64748B] dark:text-slate-400">
              Upload your first syllabus PDF to extract units, chapters, and topics into your study workspace.
            </p>
            <div className="mt-5">
              <Link to="/documents">
                <Button>
                  <Upload className="h-4 w-4" strokeWidth={1.75} />
                  Go to Documents
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
            Welcome back, {displayName}
          </h1>
          <p className="mt-0.5 text-sm text-[#64748B] dark:text-slate-400">
            Coverage across{' '}
            <span className="tabular-nums font-medium text-[#0F172A] dark:text-slate-200">
              {overview.total_subjects}
            </span>{' '}
            {overview.total_subjects === 1 ? 'subject' : 'subjects'} and{' '}
            <span className="tabular-nums font-medium text-[#0F172A] dark:text-slate-200">
              {overview.total_units}
            </span>{' '}
            {overview.total_units === 1 ? 'unit' : 'units'}.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link to="/documents">
            <Button variant="outline" size="sm">
              <Upload className="h-4 w-4" strokeWidth={1.75} />
              Upload
            </Button>
          </Link>
          <Link to="/planner">
            <Button variant="outline" size="sm">
              <CalendarDays className="h-4 w-4" strokeWidth={1.75} />
              Planner
            </Button>
          </Link>
          <Link to="/analytics">
            <Button variant="outline" size="sm">
              <BarChart3 className="h-4 w-4" strokeWidth={1.75} />
              Analytics
            </Button>
          </Link>
          <Link to="/syllabus">
            <Button size="sm">
              <BookOpen className="h-4 w-4" strokeWidth={1.75} />
              Continue Studying
            </Button>
          </Link>
        </div>
      </div>

      {/* Top 4-Card Metric Strip */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium text-[#64748B] dark:text-slate-400">
              Overall Completion
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-[#0F172A] dark:text-slate-50">
              {overview.completion_percentage.toFixed(1)}%
            </p>
            <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-[#F1F5F9] dark:bg-slate-800">
              <div
                className="h-full bg-[#0F172A] transition-all duration-300 dark:bg-slate-100"
                style={{ width: `${Math.min(100, overview.completion_percentage)}%` }}
              />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium text-[#64748B] dark:text-slate-400">
              Completed Topics
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-[#0F172A] dark:text-slate-50">
              {overview.completed_topics}
              <span className="ml-1 text-sm font-normal text-[#64748B] dark:text-slate-400">
                / {overview.total_topics}
              </span>
            </p>
            <p className="mt-1.5 text-xs tabular-nums text-[#64748B] dark:text-slate-400">
              {overview.pending_topics} pending
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium text-[#64748B] dark:text-slate-400">
              In Progress
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-[#0F172A] dark:text-slate-50">
              {overview.in_progress_topics}
            </p>
            <p className="mt-1.5 text-xs tabular-nums text-[#64748B] dark:text-slate-400">
              {overview.not_started_topics} not started
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium text-[#64748B] dark:text-slate-400">
              Needs Revision
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-amber-700 dark:text-amber-400">
              {overview.needs_revision_topics}
            </p>
            <p className="mt-1.5 text-xs text-[#64748B] dark:text-slate-400">
              Excluded from completed
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Subject-Wise Progress */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-[#E2E8F0] py-3.5 dark:border-slate-800">
          <CardTitle>Subject-Wise Progress</CardTitle>
          <Link
            to="/syllabus"
            className="inline-flex items-center gap-1 text-xs font-medium text-[#64748B] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-slate-100"
          >
            Open My Syllabus
            <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
          </Link>
        </CardHeader>
        <CardContent className="p-4">
          <div className="grid gap-3 sm:grid-cols-2">
            {subjects.map((subj) => {
              const accentColor = subj.color_hex || '#0F172A'
              return (
                <Link
                  key={subj.subject_id}
                  to={`/syllabus?subjectId=${subj.subject_id}`}
                  className="group rounded-lg border border-[#E2E8F0] bg-white p-4 transition-colors hover:bg-slate-50/80 dark:border-slate-800 dark:bg-slate-900 dark:hover:bg-slate-800/50"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span
                        className="h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{ backgroundColor: accentColor }}
                      />
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-[#0F172A] dark:text-slate-100">
                          {subj.subject_name}
                        </p>
                        <p className="text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                          {subj.code ? `${subj.code} · ` : ''}
                          {subj.total_units} {subj.total_units === 1 ? 'unit' : 'units'}
                        </p>
                      </div>
                    </div>
                    <span className="text-sm font-semibold tabular-nums text-[#0F172A] dark:text-slate-50">
                      {subj.completion_percentage.toFixed(1)}%
                    </span>
                  </div>

                  <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-[#F1F5F9] dark:bg-slate-800">
                    <div
                      className="h-full transition-all duration-300"
                      style={{
                        width: `${Math.min(100, subj.completion_percentage)}%`,
                        backgroundColor: accentColor,
                      }}
                    />
                  </div>

                  <div className="mt-2 flex items-center justify-between text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                    <span>{subj.completed_topics} completed</span>
                    <span>{subj.remaining_topics} remaining</span>
                  </div>
                </Link>
              )
            })}
          </div>
        </CardContent>
      </Card>

      {/* Study Overview 2x2 Grid */}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-[#E2E8F0] py-3.5 dark:border-slate-800">
            <CardTitle className="flex items-center gap-2">
              <CalendarDays className="h-4 w-4 text-[#64748B]" strokeWidth={1.75} />
              Today&apos;s Planned Sessions
            </CardTitle>
            <Link
              to="/planner"
              className="text-xs font-medium text-[#64748B] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-slate-100"
            >
              Open Planner
            </Link>
          </CardHeader>
          <CardContent className="p-0">
            {overdueSessions.length > 0 && (
              <div className="flex items-center justify-between border-b border-amber-200 bg-amber-50/70 px-5 py-2.5 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                <span className="tabular-nums">
                  {overdueSessions.length} overdue planned{' '}
                  {overdueSessions.length === 1 ? 'session' : 'sessions'}
                </span>
                <Link to="/planner" className="font-medium underline">
                  Review
                </Link>
              </div>
            )}

            {todaySessions.length === 0 ? (
              <p className="px-5 py-8 text-center text-xs text-[#64748B] dark:text-slate-400">
                No sessions scheduled for today.
              </p>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] dark:divide-slate-800">
                {todaySessions.map((sess) => (
                  <li
                    key={sess.id}
                    className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-[#0F172A] dark:text-slate-100">
                        {sess.topic_title || sess.title || 'Study Session'}
                      </p>
                      <p className="truncate text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                        {sess.subject_name ? `${sess.subject_name} · ` : ''}
                        {sess.planned_minutes}m planned
                      </p>
                    </div>
                    <Badge
                      variant={sess.status === 'completed' ? 'success' : 'secondary'}
                      className="capitalize"
                    >
                      {sess.status.replace(/_/g, ' ')}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-[#E2E8F0] py-3.5 dark:border-slate-800">
            <CardTitle className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-[#64748B]" strokeWidth={1.75} />
              Upcoming Exam Deadlines
            </CardTitle>
            <Link
              to="/planner"
              className="text-xs font-medium text-[#64748B] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-slate-100"
            >
              Manage Exams
            </Link>
          </CardHeader>
          <CardContent className="p-0">
            {upcomingExams.length === 0 ? (
              <p className="px-5 py-8 text-center text-xs text-[#64748B] dark:text-slate-400">
                No upcoming exam dates added yet.
              </p>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] dark:divide-slate-800">
                {upcomingExams.map((ex) => (
                  <li
                    key={ex.id}
                    className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-[#0F172A] dark:text-slate-100">
                        {ex.title}
                      </p>
                      <p className="truncate text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                        {ex.subject_name} · {ex.exam_date.slice(0, 10)}
                      </p>
                    </div>
                    <Badge
                      variant={ex.days_remaining <= 7 ? 'destructive' : 'secondary'}
                      className="tabular-nums"
                    >
                      {ex.days_remaining}d left
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="border-b border-[#E2E8F0] py-3.5 dark:border-slate-800">
            <CardTitle className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" strokeWidth={1.75} />
              Recently Completed Topics
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            {overview.recently_completed.length === 0 ? (
              <p className="px-5 py-8 text-center text-xs text-[#64748B] dark:text-slate-400">
                No completed topics yet.
              </p>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] dark:divide-slate-800">
                {overview.recently_completed.map((item) => (
                  <li
                    key={item.id}
                    className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                  >
                    <div className="min-w-0">
                      <Link
                        to={`/syllabus?subjectId=${item.subject_id}&topicId=${item.id}`}
                        className="block truncate text-sm font-medium text-[#0F172A] hover:underline dark:text-slate-100"
                      >
                        {item.title}
                      </Link>
                      <p className="truncate text-xs text-[#64748B] dark:text-slate-400">
                        {item.subject_name} · {item.unit_name}
                      </p>
                    </div>
                    <span className="shrink-0 text-xs tabular-nums text-[#64748B] dark:text-slate-400">
                      {formatShortDate(item.completed_at || item.updated_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-[#E2E8F0] py-3.5 dark:border-slate-800">
            <CardTitle className="flex items-center gap-2">
              <RotateCcw className="h-4 w-4 text-amber-600 dark:text-amber-400" strokeWidth={1.75} />
              Revisions Due Today / Overdue
            </CardTitle>
            <Link
              to="/revisions"
              className="text-xs font-medium text-[#64748B] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-slate-100"
            >
              Revision Center
            </Link>
          </CardHeader>
          <CardContent className="p-0">
            {!revisionDash ||
            (revisionDash.overdue.length === 0 &&
              revisionDash.due_today.length === 0 &&
              overview.needs_revision_list.length === 0) ? (
              <p className="px-5 py-8 text-center text-xs text-[#64748B] dark:text-slate-400">
                No revisions due today or overdue.
              </p>
            ) : (
              <ul className="divide-y divide-[#E2E8F0] dark:divide-slate-800">
                {[...revisionDash.overdue, ...revisionDash.due_today].slice(0, 5).map((rev) => (
                  <li
                    key={rev.id}
                    className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-[#0F172A] dark:text-slate-100">
                        {rev.topic_title}
                      </p>
                      <p className="truncate text-xs text-[#64748B] dark:text-slate-400">
                        {rev.subject_name} · {rev.unit_name}
                      </p>
                    </div>
                    <Link to="/revisions">
                      <Badge variant="warning">Revise</Badge>
                    </Link>
                  </li>
                ))}
                {revisionDash.overdue.length === 0 &&
                  revisionDash.due_today.length === 0 &&
                  overview.needs_revision_list.map((item) => (
                    <li
                      key={item.id}
                      className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                    >
                      <div className="min-w-0">
                        <Link
                          to={`/syllabus?subjectId=${item.subject_id}&topicId=${item.id}`}
                          className="block truncate text-sm font-medium text-[#0F172A] hover:underline dark:text-slate-100"
                        >
                          {item.title}
                        </Link>
                        <p className="truncate text-xs text-[#64748B] dark:text-slate-400">
                          {item.subject_name} · {item.unit_name}
                        </p>
                      </div>
                      <Link to={`/syllabus?subjectId=${item.subject_id}&topicId=${item.id}`}>
                        <Badge variant="warning">Review</Badge>
                      </Link>
                    </li>
                  ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
