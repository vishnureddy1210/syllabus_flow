import { useCallback, useEffect, useMemo, useState } from 'react'
import { useAuth } from "@clerk/react"
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Loader2,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
} from 'lucide-react'
import { invalidateCache } from '../lib/swrCache'
import { progressService } from '../services/progress'
import { revisionsService } from '../services/revisions'
import { settingsService } from '../services/settings'
import type {
  RevisionDashboardOut,
  RevisionOut,
  RevisionRating,
} from '../types/planner'
import type { SearchTopicItem } from '../types/progress'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'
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
import { Input, Select, Textarea } from '../components/ui/input'

type RevisionTab = 'overdue' | 'due_today' | 'upcoming' | 'recently_revised'

function todayIsoDate(): string {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function estimateSm2Interval(rev: RevisionOut, rating: RevisionRating): number {
  const count = rev.revision_count || 0
  const current = rev.interval_days || rev.frequency_days || 1
  const ease = rev.ease_factor || 2.5
  if (rating === 'hard') {
    return count === 0 ? 2 : Math.max(1, Math.round(current * 0.8))
  }
  if (rating === 'good') {
    if (count === 0) return 3
    if (count === 1) return 7
    return Math.max(1, Math.round(current * ease))
  }
  return count === 0 ? 5 : Math.max(1, Math.round(current * ease * 1.3))
}

export function RevisionCenterPage() {
  const { getToken } = useAuth()
  const todayIso = useMemo(() => todayIsoDate(), [])

  const [dashboard, setDashboard] = useState<RevisionDashboardOut | null>(null)
  const [topics, setTopics] = useState<SearchTopicItem[]>([])
  const [activeTab, setActiveTab] = useState<RevisionTab>('due_today')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [mutating, setMutating] = useState(false)
  const [banner, setBanner] = useState<string | null>(null)

  // Schedule Revision Modal
  const [scheduleOpen, setScheduleOpen] = useState(false)
  const [topicId, setTopicId] = useState('')
  const [nextDate, setNextDate] = useState(todayIso)
  const [frequencyDays, setFrequencyDays] = useState('7')
  const [defaultFrequencyDays, setDefaultFrequencyDays] = useState('7')
  const [revNotes, setRevNotes] = useState('')

  // Complete Revision Modal
  const [completeTarget, setCompleteTarget] = useState<RevisionOut | null>(null)
  const [scheduleNext, setScheduleNext] = useState(true)
  const [completeNotes, setCompleteNotes] = useState('')

  // Edit Revision Modal
  const [editTarget, setEditTarget] = useState<RevisionOut | null>(null)
  const [editDate, setEditDate] = useState('')
  const [editFreq, setEditFreq] = useState('7')
  const [editNotes, setEditNotes] = useState('')

  // Delete Confirmation
  const [deleteTarget, setDeleteTarget] = useState<RevisionOut | null>(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const token = await getToken()
      const [dash, searchRes, profile] = await Promise.all([
        revisionsService.getRevisionDashboard(token),
        progressService.searchTopics({ limit: 200 }, token),
        settingsService.getProfile(token).catch(() => null),
      ])
      if (profile) {
        const freq = String(profile.default_revision_frequency_days ?? 7)
        setDefaultFrequencyDays(freq)
        setFrequencyDays(freq)
      }
      setDashboard(dash)
      setTopics(searchRes.items)
      if (searchRes.items.length > 0 && !topicId) {
        setTopicId(searchRes.items[0].id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load revision center')
    } finally {
      setLoading(false)
    }
  }, [getToken, topicId])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const handleScheduleRevision = async () => {
    if (!topicId || !nextDate) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await revisionsService.createRevision(
        {
          topic_id: topicId,
          next_revision_date: nextDate,
          frequency_days: Math.max(1, Number(frequencyDays) || 7),
          notes: revNotes.trim() || null,
        },
        token,
      )
      setScheduleOpen(false)
      setRevNotes('')
      setBanner('Revision scheduled.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to schedule revision')
    } finally {
      setMutating(false)
    }
  }

  const handleRateRevision = async (rev: RevisionOut, rating: RevisionRating) => {
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      const updated = await revisionsService.completeRevision(
        rev.id,
        true,
        null,
        token,
        rating,
      )
      invalidateCache('dashboard:', 'analytics:')
      setBanner(
        `Reviewed "${rev.topic_title}" (${rating}) — next review in ${updated.interval_days}d.`,
      )
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record revision')
    } finally {
      setMutating(false)
    }
  }

  const handleCompleteRevision = async () => {
    if (!completeTarget) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await revisionsService.completeRevision(
        completeTarget.id,
        scheduleNext,
        completeNotes.trim() || null,
        token,
      )
      setCompleteTarget(null)
      setCompleteNotes('')
      setBanner('Revision marked complete.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to complete revision')
    } finally {
      setMutating(false)
    }
  }

  const handleEditRevision = async () => {
    if (!editTarget) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await revisionsService.updateRevision(
        editTarget.id,
        {
          next_revision_date: editDate || undefined,
          frequency_days: Math.max(1, Number(editFreq) || 7),
          notes: editNotes.trim() || null,
        },
        token,
      )
      setEditTarget(null)
      setBanner('Revision schedule updated.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update revision')
    } finally {
      setMutating(false)
    }
  }

  const handleDeleteRevision = async () => {
    if (!deleteTarget) return
    setMutating(true)
    try {
      const token = await getToken()
      await revisionsService.deleteRevision(deleteTarget.id, token)
      setDeleteTarget(null)
      setBanner('Revision schedule deleted.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete revision')
    } finally {
      setMutating(false)
    }
  }

  const tabs: { key: RevisionTab; label: string; count: number; accent: string }[] = [
    {
      key: 'overdue',
      label: 'Overdue',
      count: dashboard?.overdue.length ?? 0,
      accent: 'text-red-600 dark:text-red-400',
    },
    {
      key: 'due_today',
      label: 'Due Today',
      count: dashboard?.due_today.length ?? 0,
      accent: 'text-amber-600 dark:text-amber-400',
    },
    {
      key: 'upcoming',
      label: 'Upcoming',
      count: dashboard?.upcoming.length ?? 0,
      accent: 'text-slate-900 dark:text-slate-100',
    },
    {
      key: 'recently_revised',
      label: 'Recently Revised',
      count: dashboard?.recently_revised.length ?? 0,
      accent: 'text-emerald-600 dark:text-emerald-400',
    },
  ]

  const currentItems = dashboard ? dashboard[activeTab] : []

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
            Revision Center
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Track spaced revision schedules across overdue, due today, and upcoming topics.
          </p>
        </div>
        <Button
          onClick={() => {
            setFrequencyDays(defaultFrequencyDays)
            setScheduleOpen(true)
          }}
          disabled={topics.length === 0}
        >
          <Plus className="h-4 w-4" strokeWidth={1.75} />
          Schedule Revision
        </Button>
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

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          <span>{error}</span>
        </div>
      )}

      {/* Metric Strip / Interactive Bucket Selector */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {tabs.map((tab) => {
          const active = activeTab === tab.key
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveTab(tab.key)}
              className={`rounded-lg border p-4 text-left transition-colors ${
                active
                  ? 'border-slate-900 bg-white dark:border-slate-200 dark:bg-slate-900'
                  : 'border-slate-200 bg-white hover:bg-slate-50/80 dark:border-slate-800 dark:bg-slate-900 dark:hover:bg-slate-800/40'
              }`}
            >
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
                {tab.label}
              </p>
              <p
                className={`mt-1.5 text-2xl font-semibold tracking-tight tabular-nums ${tab.accent}`}
              >
                {tab.count}
              </p>
            </button>
          )
        })}
      </div>

      {/* Revision List */}
      {loading ? (
        <div className="space-y-3" aria-busy="true" aria-label="Loading revisions">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="flex items-center justify-between gap-4 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="space-y-2 flex-1">
                <Skeleton className="h-4 w-1/2" />
                <Skeleton className="h-3 w-1/3" />
              </div>
              <div className="flex gap-1.5">
                <Skeleton className="h-7 w-14" />
                <Skeleton className="h-7 w-14" />
                <Skeleton className="h-7 w-14" />
              </div>
            </div>
          ))}
          <ColdStartNotice active={loading} />
        </div>
      ) : currentItems.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12 text-center">
            <RotateCcw className="h-6 w-6 text-slate-400" strokeWidth={1.75} />
            <p className="mt-3 text-sm font-medium text-slate-900 dark:text-slate-100">
              No revisions in {tabs.find((t) => t.key === activeTab)?.label}
            </p>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              {topics.length === 0
                ? 'Upload and confirm a syllabus first to schedule topic revisions.'
                : 'Schedule a revision for any topic to keep concepts sharp.'}
            </p>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {currentItems.map((rev) => (
              <div
                key={rev.id}
                className="flex flex-col gap-3 px-4 py-3.5 transition-colors hover:bg-slate-50/80 dark:hover:bg-slate-800/40 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                      {rev.topic_title || 'Topic'}
                    </p>
                    <Badge variant="secondary" className="tabular-nums">
                      Revised {rev.revision_count}x
                    </Badge>
                    <Badge variant="outline" className="tabular-nums">
                      Every {rev.frequency_days}d
                    </Badge>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                    {rev.subject_name && <span>{rev.subject_name}</span>}
                    {rev.unit_name && <span>· {rev.unit_name}</span>}
                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <Calendar className="h-3.5 w-3.5" strokeWidth={1.75} />
                      Next: {rev.next_revision_date}
                    </span>
                  </div>
                  {rev.notes && (
                    <p className="mt-1.5 text-xs text-slate-600 dark:text-slate-300">
                      {rev.notes}
                    </p>
                  )}
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                  {activeTab !== 'recently_revised' && (
                    <>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => void handleRateRevision(rev, 'hard')}
                        disabled={mutating}
                        className="h-7 gap-1 px-2.5 text-xs"
                      >
                        <span>Hard</span>
                        <span className="text-[11px] text-slate-400 tabular-nums">
                          {estimateSm2Interval(rev, 'hard')}d
                        </span>
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => void handleRateRevision(rev, 'good')}
                        disabled={mutating}
                        className="h-7 gap-1 px-2.5 text-xs"
                      >
                        <span>Good</span>
                        <span className="text-[11px] text-slate-400 tabular-nums">
                          {estimateSm2Interval(rev, 'good')}d
                        </span>
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => void handleRateRevision(rev, 'easy')}
                        disabled={mutating}
                        className="h-7 gap-1 px-2.5 text-xs"
                      >
                        <span>Easy</span>
                        <span className="text-[11px] text-slate-300 dark:text-slate-600 tabular-nums">
                          {estimateSm2Interval(rev, 'easy')}d
                        </span>
                      </Button>
                    </>
                  )}
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => {
                      setEditTarget(rev)
                      setEditDate(rev.next_revision_date ?? todayIso)
                      setEditFreq(String(rev.frequency_days))
                      setEditNotes(rev.notes || '')
                    }}
                    aria-label="Edit revision"
                    className="h-7 w-7 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                  >
                    <Pencil className="h-4 w-4" strokeWidth={1.75} />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => setDeleteTarget(rev)}
                    aria-label="Delete revision"
                    className="h-7 w-7 text-slate-400 hover:text-red-600 dark:hover:text-red-400"
                  >
                    <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Schedule Revision Dialog */}
      <Dialog open={scheduleOpen} onOpenChange={setScheduleOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Schedule Topic Revision</DialogTitle>
            <DialogDescription>
              Set a target date and recurring interval for spaced review.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Topic
              </label>
              <Select
                value={topicId}
                onChange={(e) => setTopicId(e.target.value)}
              >
                {topics.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.subject_name} — {t.title}
                  </option>
                ))}
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Next Revision Date
                </label>
                <Input
                  type="date"
                  value={nextDate}
                  onChange={(e) => setNextDate(e.target.value)}
                  className="tabular-nums"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Frequency (days)
                </label>
                <Input
                  type="number"
                  min={1}
                  max={90}
                  value={frequencyDays}
                  onChange={(e) => setFrequencyDays(e.target.value)}
                  className="tabular-nums"
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Notes (optional)
              </label>
              <Textarea
                rows={2}
                value={revNotes}
                onChange={(e) => setRevNotes(e.target.value)}
                placeholder="Focus on derivations or past paper questions..."
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setScheduleOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => void handleScheduleRevision()} disabled={mutating}>
              {mutating && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />}
              Schedule
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Complete Revision Dialog */}
      <Dialog
        open={Boolean(completeTarget)}
        onOpenChange={(open) => {
          if (!open) setCompleteTarget(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Mark Revision Complete</DialogTitle>
            <DialogDescription>{completeTarget?.topic_title}</DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <label className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300 tabular-nums">
              <input
                type="checkbox"
                checked={scheduleNext}
                onChange={(e) => setScheduleNext(e.target.checked)}
                className="rounded border-slate-300 text-slate-900 focus:ring-slate-900"
              />
              Schedule next revision automatically in {completeTarget?.frequency_days} days
            </label>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Revision Notes (optional)
              </label>
              <Textarea
                rows={2}
                value={completeNotes}
                onChange={(e) => setCompleteNotes(e.target.value)}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCompleteTarget(null)}>
              Cancel
            </Button>
            <Button onClick={() => void handleCompleteRevision()} disabled={mutating}>
              {mutating && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />}
              Confirm Revised
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Edit Revision Dialog */}
      <Dialog
        open={Boolean(editTarget)}
        onOpenChange={(open) => {
          if (!open) setEditTarget(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Edit Revision Schedule</DialogTitle>
            <DialogDescription>{editTarget?.topic_title}</DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Next Date
                </label>
                <Input
                  type="date"
                  value={editDate}
                  onChange={(e) => setEditDate(e.target.value)}
                  className="tabular-nums"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Frequency (days)
                </label>
                <Input
                  type="number"
                  min={1}
                  max={90}
                  value={editFreq}
                  onChange={(e) => setEditFreq(e.target.value)}
                  className="tabular-nums"
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                Notes
              </label>
              <Textarea
                rows={2}
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setEditTarget(null)}>
              Cancel
            </Button>
            <Button onClick={() => void handleEditRevision()} disabled={mutating}>
              {mutating && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />}
              Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Delete Confirmation Dialog */}
      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete Revision Schedule?</DialogTitle>
            <DialogDescription>
              Remove revision schedule for &ldquo;{deleteTarget?.topic_title}&rdquo;?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => void handleDeleteRevision()}
              disabled={mutating}
            >
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
