import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from "@clerk/react"
import {
  AlertCircle,
  BarChart3,
  CheckCircle2,
  Download,
  Loader2,
  RefreshCw,
  Upload,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useTheme } from '../context/ThemeContext'
import { getCached, setCached } from '../lib/swrCache'
import { analyticsService } from '../services/analytics'
import { progressService } from '../services/progress'
import type {
  AnalyticsSummaryOut,
  CompletionTrendPoint,
  DailyActivityPoint,
} from '../types/analytics'
import type { SubjectProgressOut } from '../types/progress'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { ColdStartNotice } from '../components/ui/ColdStartNotice'
import { Skeleton } from '../components/ui/skeleton'
import { Select } from '../components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../components/ui/table'

type PendingMode = 'status' | 'priority'

const PIE_COLORS = ['#64748b', '#0f172a', '#d97706']
const PIE_COLORS_DARK = ['#64748b', '#e2e8f0', '#f59e0b']
const PRIORITY_COLORS = ['#dc2626', '#0f172a', '#64748b']
const PRIORITY_COLORS_DARK = ['#ef4444', '#e2e8f0', '#64748b']

function formatStudyTime(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  if (h === 0) return `${m}m`
  return `${h}h ${m}m`
}

function shortDateLabel(isoDate: string): string {
  const [, m, d] = isoDate.split('-')
  return `${m}/${d}`
}

interface AnalyticsBundle {
  subjects: SubjectProgressOut[]
  summary: AnalyticsSummaryOut
  activity: DailyActivityPoint[]
  trend: CompletionTrendPoint[]
}

export function AnalyticsPage() {
  const { getToken } = useAuth()
  const { theme } = useTheme()

  const [selectedSubjectId, setSelectedSubjectId] = useState('')
  const [days, setDays] = useState<7 | 14 | 30>(14)
  const [pendingMode, setPendingMode] = useState<PendingMode>('status')

  const cacheKey = `analytics:${selectedSubjectId || 'all'}:${days}`
  const initialCache = getCached<AnalyticsBundle>(cacheKey)

  const [subjects, setSubjects] = useState<SubjectProgressOut[]>(initialCache?.subjects ?? [])
  const [summary, setSummary] = useState<AnalyticsSummaryOut | null>(initialCache?.summary ?? null)
  const [activity, setActivity] = useState<DailyActivityPoint[]>(initialCache?.activity ?? [])
  const [trend, setTrend] = useState<CompletionTrendPoint[]>(initialCache?.trend ?? [])

  const [loading, setLoading] = useState(!initialCache)
  const [error, setError] = useState<string | null>(null)
  const [exporting, setExporting] = useState<'csv' | 'pdf' | null>(null)
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; message: string } | null>(null)

  const loadAnalytics = useCallback(async () => {
    const cached = getCached<AnalyticsBundle>(cacheKey)
    if (cached) {
      setSubjects(cached.subjects)
      setSummary(cached.summary)
      setActivity(cached.activity)
      setTrend(cached.trend)
      setLoading(false)
    } else {
      setLoading(true)
    }
    setError(null)
    try {
      const token = await getToken()
      const [subjList, summaryData, activityData, trendData] = await Promise.all([
        progressService.getSubjectProgress(token),
        analyticsService.getSummary(token, selectedSubjectId || undefined),
        analyticsService.getWeeklyActivity(token, days),
        analyticsService.getCompletionTrend(token, days),
      ])
      setSubjects(subjList)
      setSummary(summaryData)
      setActivity(activityData)
      setTrend(trendData)
      setCached<AnalyticsBundle>(cacheKey, {
        subjects: subjList,
        summary: summaryData,
        activity: activityData,
        trend: trendData,
      })
    } catch (err) {
      if (!cached) {
        setError(err instanceof Error ? err.message : 'Failed to load analytics')
      }
    } finally {
      setLoading(false)
    }
  }, [getToken, selectedSubjectId, days, cacheKey])

  useEffect(() => {
    void loadAnalytics()
  }, [loadAnalytics])

  const handleExport = async (format: 'csv' | 'pdf') => {
    setExporting(format)
    setBanner(null)
    try {
      const token = await getToken()
      await analyticsService.exportReport(format, token)
      setBanner({
        type: 'success',
        message: `Downloaded syllabusflow_report.${format}.`,
      })
    } catch (err) {
      setBanner({
        type: 'error',
        message:
          err instanceof Error
            ? err.message
            : `Failed to export ${format.toUpperCase()}`,
      })
    } finally {
      setExporting(null)
    }
  }

  const isDark = theme === 'dark'
  const axisColor = isDark ? '#94a3b8' : '#64748b'
  const gridColor = isDark ? '#1e293b' : '#e2e8f0'
  const primaryBarColor = isDark ? '#e2e8f0' : '#0f172a'
  const secondaryBarColor = isDark ? '#64748b' : '#475569'
  const tooltipStyle = useMemo(
    () => ({
      backgroundColor: isDark ? '#0f172a' : '#ffffff',
      borderColor: isDark ? '#1e293b' : '#e2e8f0',
      borderRadius: '0.5rem',
      fontSize: '12px',
      color: isDark ? '#f8fafc' : '#0f172a',
      boxShadow: '0 1px 2px 0 rgb(0 0 0 / 0.05)',
    }),
    [isDark],
  )

  const pendingChartData = useMemo(() => {
    if (!summary) return []
    if (pendingMode === 'status') {
      const s = summary.pending_distribution.by_status
      return [
        { name: 'Not Started', value: s.not_started },
        { name: 'In Progress', value: s.in_progress },
        { name: 'Needs Revision', value: s.needs_revision },
      ].filter((d) => d.value > 0)
    }
    const p = summary.pending_distribution.by_priority
    return [
      { name: 'High', value: p.high },
      { name: 'Medium', value: p.medium },
      { name: 'Low', value: p.low },
    ].filter((d) => d.value > 0)
  }, [summary, pendingMode])

  if (loading) {
    return (
      <div className="space-y-6" aria-busy="true" aria-label="Loading analytics">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-2">
            <Skeleton className="h-7 w-36" />
            <Skeleton className="h-4 w-64" />
          </div>
          <div className="flex gap-2">
            <Skeleton className="h-9 w-36" />
            <Skeleton className="h-9 w-28" />
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {[1, 2, 3, 4, 5].map((i) => (
            <div
              key={i}
              className="space-y-2 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <Skeleton className="h-3 w-20" />
              <Skeleton className="h-7 w-14" />
            </div>
          ))}
        </div>
        <div className="grid gap-6 lg:grid-cols-2">
          {[1, 2].map((i) => (
            <div
              key={i}
              className="space-y-4 rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
            >
              <Skeleton className="h-4 w-44" />
              <Skeleton className="h-64 w-full" />
            </div>
          ))}
        </div>
        <ColdStartNotice active={loading} />
      </div>
    )
  }

  if (error || !summary) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
          Analytics
        </h1>
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            <span>{error || 'Unable to load analytics'}</span>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void loadAnalytics()}
            className="border-red-300 text-red-700 hover:bg-red-100 dark:border-red-800 dark:text-red-200"
          >
            <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
            Retry
          </Button>
        </div>
      </div>
    )
  }

  if (summary.overall.total_topics === 0 && !selectedSubjectId) {
    return (
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
            Analytics
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Track syllabus progress, study time, and revision consistency.
          </p>
        </div>
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12 text-center">
            <BarChart3 className="h-6 w-6 text-slate-400" strokeWidth={1.75} />
            <h2 className="mt-3 text-sm font-medium text-slate-900 dark:text-slate-100">
              No analytics data yet
            </h2>
            <p className="mt-1 max-w-sm text-xs text-slate-500 dark:text-slate-400">
              Upload and confirm a syllabus document to view completion metrics, study trends, and downloadable reports.
            </p>
            <Link to="/documents" className="mt-4">
              <Button>
                <Upload className="h-4 w-4" strokeWidth={1.75} />
                Upload Syllabus
              </Button>
            </Link>
          </CardContent>
        </Card>
      </div>
    )
  }

  const piePalette =
    pendingMode === 'status'
      ? isDark
        ? PIE_COLORS_DARK
        : PIE_COLORS
      : isDark
        ? PRIORITY_COLORS_DARK
        : PRIORITY_COLORS

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
            Analytics
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Subject progress, daily study velocity, and exportable academic reports.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select
            value={selectedSubjectId}
            onChange={(e) => setSelectedSubjectId(e.target.value)}
            className="w-auto min-w-[150px]"
          >
            <option value="">All Subjects</option>
            {subjects.map((sub) => (
              <option key={sub.subject_id} value={sub.subject_id}>
                {sub.subject_name}
              </option>
            ))}
          </Select>

          <Select
            value={days}
            onChange={(e) => setDays(Number(e.target.value) as 7 | 14 | 30)}
            className="w-auto"
          >
            <option value={7}>Last 7 days</option>
            <option value={14}>Last 14 days</option>
            <option value={30}>Last 30 days</option>
          </Select>

          <Button
            variant="outline"
            onClick={() => void handleExport('csv')}
            disabled={exporting !== null}
          >
            {exporting === 'csv' ? (
              <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
            ) : (
              <Download className="h-4 w-4" strokeWidth={1.75} />
            )}
            Export CSV
          </Button>

          <Button
            onClick={() => void handleExport('pdf')}
            disabled={exporting !== null}
          >
            {exporting === 'pdf' ? (
              <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
            ) : (
              <Download className="h-4 w-4" strokeWidth={1.75} />
            )}
            Export PDF
          </Button>
        </div>
      </div>

      {/* Export Banner */}
      {banner && (
        <div
          className={`flex items-center justify-between rounded-lg border px-4 py-3 text-sm ${
            banner.type === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200'
              : 'border-red-200 bg-red-50 text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300'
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
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setBanner(null)}
            className="h-7 px-2 text-xs"
          >
            Dismiss
          </Button>
        </div>
      )}

      {/* Top KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Completion
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {summary.overall.completion_percentage}%
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Topics Done
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {summary.overall.completed_topics}
              <span className="text-sm font-normal text-slate-400">
                /{summary.overall.total_topics}
              </span>
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Study Time
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {formatStudyTime(summary.overall.total_study_minutes)}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Sessions Done
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {summary.overall.completed_sessions_count}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Revisions Done
            </p>
            <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
              {summary.revision_performance.total_revisions_completed}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Charts Row 1: Subject Completion & Completion Trend */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-semibold">
              Subject-Wise Completion (%)
            </CardTitle>
          </CardHeader>
          <CardContent>
            {summary.subject_completion.length === 0 ? (
              <p className="py-12 text-center text-xs text-slate-500">
                No subjects available.
              </p>
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <BarChart
                  data={summary.subject_completion}
                  margin={{ top: 10, right: 16, left: -10, bottom: 10 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                  <XAxis
                    dataKey="subject_name"
                    tick={{ fill: axisColor, fontSize: 11 }}
                    axisLine={{ stroke: gridColor }}
                    tickLine={false}
                  />
                  <YAxis
                    domain={[0, 100]}
                    tick={{ fill: axisColor, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    unit="%"
                  />
                  <Tooltip
                    contentStyle={tooltipStyle}
                    formatter={(value) => [`${value}%`, 'Completion']}
                  />
                  <Bar
                    dataKey="completion_percentage"
                    name="Completion %"
                    fill={primaryBarColor}
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-semibold tabular-nums">
              Topics Completed Over Time ({days}d)
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={280}>
              <AreaChart
                data={trend}
                margin={{ top: 10, right: 16, left: -10, bottom: 10 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                <XAxis
                  dataKey="date"
                  tickFormatter={shortDateLabel}
                  tick={{ fill: axisColor, fontSize: 11 }}
                  axisLine={{ stroke: gridColor }}
                  tickLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fill: axisColor, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                <Area
                  type="monotone"
                  dataKey="cumulative_completed"
                  name="Cumulative Completed"
                  stroke={primaryBarColor}
                  fill={primaryBarColor}
                  fillOpacity={0.1}
                  strokeWidth={2}
                />
                <Area
                  type="monotone"
                  dataKey="daily_completed"
                  name="Daily Completed"
                  stroke="#10b981"
                  fill="#10b981"
                  fillOpacity={0.12}
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Charts Row 2: Daily Study Activity & Pending Distribution */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-semibold tabular-nums">
              Daily Study Activity (minutes)
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={280}>
              <BarChart
                data={activity}
                margin={{ top: 10, right: 16, left: -10, bottom: 10 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                <XAxis
                  dataKey="date"
                  tickFormatter={shortDateLabel}
                  tick={{ fill: axisColor, fontSize: 11 }}
                  axisLine={{ stroke: gridColor }}
                  tickLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fill: axisColor, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  formatter={(value) => [`${value} min`, 'Study Time']}
                />
                <Bar
                  dataKey="study_minutes"
                  name="Study Minutes"
                  fill={secondaryBarColor}
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-semibold">
              Pending Topic Distribution
            </CardTitle>
            <div className="flex rounded-md border border-slate-200 bg-[#FAFAFA] p-0.5 text-xs dark:border-slate-800 dark:bg-slate-950">
              <button
                type="button"
                onClick={() => setPendingMode('status')}
                className={`rounded px-2.5 py-1 font-medium transition-colors ${
                  pendingMode === 'status'
                    ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                By Status
              </button>
              <button
                type="button"
                onClick={() => setPendingMode('priority')}
                className={`rounded px-2.5 py-1 font-medium transition-colors ${
                  pendingMode === 'priority'
                    ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                By Priority
              </button>
            </div>
          </CardHeader>
          <CardContent>
            {pendingChartData.length === 0 ? (
              <div className="flex h-[280px] flex-col items-center justify-center text-xs text-slate-500">
                <CheckCircle2
                  className="mb-2 h-6 w-6 text-emerald-500"
                  strokeWidth={1.75}
                />
                All topics are completed.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <PieChart>
                  <Pie
                    data={pendingChartData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={62}
                    outerRadius={95}
                    paddingAngle={2}
                  >
                    {pendingChartData.map((_, idx) => (
                      <Cell
                        key={idx}
                        fill={piePalette[idx % piePalette.length]}
                      />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                </PieChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Bottom Row: Unit-Wise Table & Revision Summary */}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
            <CardTitle className="text-sm font-semibold">
              Unit-Wise Completion
            </CardTitle>
          </CardHeader>
          {summary.unit_completion.length === 0 ? (
            <CardContent className="p-4 text-xs text-slate-500">
              No units available.
            </CardContent>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Unit</TableHead>
                  <TableHead>Subject</TableHead>
                  <TableHead className="text-right">Completed</TableHead>
                  <TableHead className="w-36 text-right">Progress</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {summary.unit_completion.map((u) => (
                  <TableRow key={u.unit_id}>
                    <TableCell className="font-medium text-slate-900 dark:text-slate-100">
                      {u.unit_number ? `Unit ${u.unit_number}: ` : ''}
                      {u.unit_name}
                    </TableCell>
                    <TableCell className="text-slate-500 dark:text-slate-400">
                      {u.subject_name}
                    </TableCell>
                    <TableCell className="text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {u.completed_topics}/{u.total_topics}
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-2">
                        <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                          <div
                            className="h-full rounded-full bg-slate-900 dark:bg-slate-100"
                            style={{
                              width: `${Math.min(100, u.completion_percentage)}%`,
                            }}
                          />
                        </div>
                        <span className="w-11 text-xs font-medium tabular-nums text-slate-700 dark:text-slate-300">
                          {u.completion_percentage}%
                        </span>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Card>

        <Card>
          <CardHeader className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
            <CardTitle className="text-sm font-semibold">
              Revision Performance
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4">
            <div className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
              <div className="flex items-center justify-between py-2.5 first:pt-0">
                <span className="text-slate-600 dark:text-slate-400">
                  Total Scheduled
                </span>
                <span className="font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                  {summary.revision_performance.total_scheduled}
                </span>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <span className="text-slate-600 dark:text-slate-400">
                  Overdue
                </span>
                <span className="font-semibold tabular-nums text-red-600 dark:text-red-400">
                  {summary.revision_performance.overdue}
                </span>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <span className="text-slate-600 dark:text-slate-400">
                  Due Today
                </span>
                <span className="font-semibold tabular-nums text-amber-600 dark:text-amber-400">
                  {summary.revision_performance.due_today}
                </span>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <span className="text-slate-600 dark:text-slate-400">
                  Upcoming
                </span>
                <span className="font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                  {summary.revision_performance.upcoming}
                </span>
              </div>
              <div className="flex items-center justify-between py-2.5 last:pb-0">
                <span className="text-slate-600 dark:text-slate-400">
                  Topics Needing Revision
                </span>
                <span className="font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                  {summary.revision_performance.topics_needing_revision}
                </span>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
