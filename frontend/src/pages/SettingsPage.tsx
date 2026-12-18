import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { useAuth } from '@clerk/clerk-react'
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Download,
  Loader2,
  Moon,
  Plus,
  Sliders,
  Sun,
  Trash2,
} from 'lucide-react'
import { useTheme } from '../context/ThemeContext'
import { analyticsService } from '../services/analytics'
import { settingsService } from '../services/settings'
import type { AcademicYearOut, SemesterOut } from '../types/settings'
import { Button } from '../components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '../components/ui/card'
import { Input, Select } from '../components/ui/input'

export function SettingsPage() {
  const { getToken } = useAuth()
  const { theme, toggleTheme } = useTheme()

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [banner, setBanner] = useState<string | null>(null)
  const [savingPrefs, setSavingPrefs] = useState(false)
  const [mutating, setMutating] = useState(false)
  const [exporting, setExporting] = useState<'csv' | 'pdf' | null>(null)

  // Study Preferences
  const [defaultDailyHours, setDefaultDailyHours] = useState('2')
  const [defaultRevisionDays, setDefaultRevisionDays] = useState('7')
  const [defaultTopicMinutes, setDefaultTopicMinutes] = useState('45')

  // Academic Years & Semesters
  const [years, setYears] = useState<AcademicYearOut[]>([])
  const [semesters, setSemesters] = useState<SemesterOut[]>([])

  const [newYearName, setNewYearName] = useState('')
  const [newSemYearId, setNewSemYearId] = useState('')
  const [newSemName, setNewSemName] = useState('')
  const [newSemNumber, setNewSemNumber] = useState('')

  const loadSettings = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const token = await getToken()
      const [profile, yearsList, semList] = await Promise.all([
        settingsService.getProfile(token),
        settingsService.listAcademicYears(token),
        settingsService.listSemesters(token),
      ])
      setDefaultDailyHours(String(profile.default_daily_hours ?? 2.0))
      setDefaultRevisionDays(String(profile.default_revision_frequency_days ?? 7))
      setDefaultTopicMinutes(String(profile.default_topic_minutes ?? 45))
      setYears(yearsList)
      setSemesters(semList)
      if (yearsList.length > 0) {
        setNewSemYearId((prev) =>
          prev && yearsList.some((y) => y.id === prev) ? prev : yearsList[0].id,
        )
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load settings')
    } finally {
      setLoading(false)
    }
  }, [getToken])

  useEffect(() => {
    void loadSettings()
  }, [loadSettings])

  const handleSavePreferences = async (e: FormEvent) => {
    e.preventDefault()
    setSavingPrefs(true)
    setBanner(null)
    setError(null)
    try {
      const token = await getToken()
      const updated = await settingsService.updateProfile(
        {
          default_daily_hours: Math.min(
            16,
            Math.max(0.5, Number(defaultDailyHours) || 2.0),
          ),
          default_revision_frequency_days: Math.min(
            90,
            Math.max(1, Math.round(Number(defaultRevisionDays) || 7)),
          ),
          default_topic_minutes: Math.min(
            240,
            Math.max(10, Math.round(Number(defaultTopicMinutes) || 45)),
          ),
        },
        token,
      )
      setDefaultDailyHours(String(updated.default_daily_hours))
      setDefaultRevisionDays(String(updated.default_revision_frequency_days))
      setDefaultTopicMinutes(String(updated.default_topic_minutes))
      setBanner('Study preferences saved.')
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to save study preferences',
      )
    } finally {
      setSavingPrefs(false)
    }
  }

  const handleAddYear = async (e: FormEvent) => {
    e.preventDefault()
    if (!newYearName.trim()) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await settingsService.createAcademicYear({ name: newYearName.trim() }, token)
      setNewYearName('')
      setBanner('Academic year added.')
      await loadSettings()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add academic year')
    } finally {
      setMutating(false)
    }
  }

  const handleDeleteYear = async (id: string) => {
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await settingsService.deleteAcademicYear(id, token)
      setBanner('Academic year deleted.')
      await loadSettings()
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to delete academic year',
      )
    } finally {
      setMutating(false)
    }
  }

  const handleAddSemester = async (e: FormEvent) => {
    e.preventDefault()
    if (!newSemYearId || !newSemName.trim()) return
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await settingsService.createSemester(
        {
          academic_year_id: newSemYearId,
          name: newSemName.trim(),
          semester_number: newSemNumber.trim() ? Number(newSemNumber) : null,
        },
        token,
      )
      setNewSemName('')
      setNewSemNumber('')
      setBanner('Semester added.')
      await loadSettings()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add semester')
    } finally {
      setMutating(false)
    }
  }

  const handleDeleteSemester = async (id: string) => {
    setMutating(true)
    setError(null)
    try {
      const token = await getToken()
      await settingsService.deleteSemester(id, token)
      setBanner('Semester deleted.')
      await loadSettings()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete semester')
    } finally {
      setMutating(false)
    }
  }

  const handleExport = async (format: 'csv' | 'pdf') => {
    setExporting(format)
    setBanner(null)
    setError(null)
    try {
      const token = await getToken()
      await analyticsService.exportReport(format, token)
      setBanner(`Downloaded syllabusflow_report.${format}.`)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : `Failed to export ${format.toUpperCase()}`,
      )
    } finally {
      setExporting(null)
    }
  }

  if (loading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="h-10 w-48 animate-pulse rounded-lg bg-slate-200 dark:bg-slate-800" />
        <div className="h-64 animate-pulse rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900" />
        <div className="h-64 animate-pulse rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900" />
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
          Settings
        </h1>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Configure study defaults, manage academic terms, and export your progress data.
        </p>
      </div>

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

      {/* Study Preferences */}
      <Card>
        <CardHeader className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Sliders className="h-4 w-4 text-slate-500" strokeWidth={1.75} />
            <CardTitle className="text-base font-semibold">
              Study Preferences
            </CardTitle>
          </div>
          <CardDescription>
            Defaults used automatically in the Study Planner and Revision Center.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-5">
          <form onSubmit={(e) => void handleSavePreferences(e)} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Daily Study Target (hours)
                </label>
                <Input
                  type="number"
                  step="0.5"
                  min={0.5}
                  max={16}
                  value={defaultDailyHours}
                  onChange={(e) => setDefaultDailyHours(e.target.value)}
                  className="tabular-nums"
                />
                <p className="mt-1 text-[11px] text-slate-400">
                  Pre-fills Smart Schedule generator
                </p>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Revision Frequency (days)
                </label>
                <Input
                  type="number"
                  min={1}
                  max={90}
                  value={defaultRevisionDays}
                  onChange={(e) => setDefaultRevisionDays(e.target.value)}
                  className="tabular-nums"
                />
                <p className="mt-1 text-[11px] text-slate-400">
                  Pre-fills Revision Center interval
                </p>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Topic Duration (minutes)
                </label>
                <Input
                  type="number"
                  min={10}
                  max={240}
                  step={5}
                  value={defaultTopicMinutes}
                  onChange={(e) => setDefaultTopicMinutes(e.target.value)}
                  className="tabular-nums"
                />
                <p className="mt-1 text-[11px] text-slate-400">
                  Fallback for unestimated topics
                </p>
              </div>
            </div>
            <div className="flex justify-end">
              <Button type="submit" disabled={savingPrefs}>
                {savingPrefs && (
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
                )}
                Save Preferences
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Academic Years & Semesters */}
      <Card>
        <CardHeader className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Calendar className="h-4 w-4 text-slate-500" strokeWidth={1.75} />
            <CardTitle className="text-base font-semibold">
              Academic Years &amp; Semesters
            </CardTitle>
          </div>
          <CardDescription>
            Organize your syllabus uploads across academic terms or exam tracks.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-5">
          <div className="grid gap-6 md:grid-cols-2">
            {/* Academic Years */}
            <div className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Academic Years
              </h3>
              <form
                onSubmit={(e) => void handleAddYear(e)}
                className="flex gap-2"
              >
                <Input
                  type="text"
                  value={newYearName}
                  onChange={(e) => setNewYearName(e.target.value)}
                  placeholder="e.g., 2026-2027"
                />
                <Button
                  type="submit"
                  variant="outline"
                  disabled={mutating || !newYearName.trim()}
                >
                  <Plus className="h-4 w-4" strokeWidth={1.75} />
                  Add
                </Button>
              </form>

              {years.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  No academic years added yet.
                </p>
              ) : (
                <div className="divide-y divide-slate-200 rounded-lg border border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                  {years.map((yr) => (
                    <div
                      key={yr.id}
                      className="flex items-center justify-between px-3 py-2 text-sm"
                    >
                      <span className="font-medium text-slate-800 dark:text-slate-200 tabular-nums">
                        {yr.name}
                      </span>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void handleDeleteYear(yr.id)}
                        disabled={mutating}
                        aria-label={`Delete ${yr.name}`}
                        className="h-7 w-7 text-slate-400 hover:text-red-600 dark:hover:text-red-400"
                      >
                        <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Semesters */}
            <div className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Semesters
              </h3>
              <form
                onSubmit={(e) => void handleAddSemester(e)}
                className="space-y-2"
              >
                <Select
                  value={newSemYearId}
                  onChange={(e) => setNewSemYearId(e.target.value)}
                  disabled={years.length === 0}
                >
                  {years.length === 0 ? (
                    <option value="">Add an academic year first</option>
                  ) : (
                    years.map((yr) => (
                      <option key={yr.id} value={yr.id}>
                        {yr.name}
                      </option>
                    ))
                  )}
                </Select>
                <div className="flex gap-2">
                  <Input
                    type="text"
                    value={newSemName}
                    onChange={(e) => setNewSemName(e.target.value)}
                    placeholder="e.g., Fall Semester"
                    className="flex-1"
                  />
                  <Input
                    type="number"
                    min={1}
                    max={12}
                    value={newSemNumber}
                    onChange={(e) => setNewSemNumber(e.target.value)}
                    placeholder="#"
                    className="w-16 tabular-nums"
                  />
                  <Button
                    type="submit"
                    variant="outline"
                    disabled={mutating || !newSemYearId || !newSemName.trim()}
                  >
                    <Plus className="h-4 w-4" strokeWidth={1.75} />
                    Add
                  </Button>
                </div>
              </form>

              {semesters.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  No semesters added yet.
                </p>
              ) : (
                <div className="divide-y divide-slate-200 rounded-lg border border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                  {semesters.map((sem) => {
                    const yrName =
                      years.find((y) => y.id === sem.academic_year_id)?.name ?? ''
                    return (
                      <div
                        key={sem.id}
                        className="flex items-center justify-between px-3 py-2 text-sm"
                      >
                        <div className="min-w-0">
                          <span className="font-medium text-slate-800 dark:text-slate-200">
                            {sem.name}
                          </span>
                          {yrName && (
                            <span className="ml-2 text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                              ({yrName})
                            </span>
                          )}
                        </div>
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => void handleDeleteSemester(sem.id)}
                          disabled={mutating}
                          aria-label={`Delete ${sem.name}`}
                          className="h-7 w-7 text-slate-400 hover:text-red-600 dark:hover:text-red-400"
                        >
                          <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                        </Button>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Appearance & Data Export */}
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
            <CardTitle className="text-base font-semibold">Appearance</CardTitle>
            <CardDescription>
              Switch between light and dark interface themes.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex items-center justify-between p-5">
            <span className="text-sm text-slate-700 dark:text-slate-300">
              Current theme:{' '}
              <strong className="font-medium capitalize text-slate-900 dark:text-slate-100">
                {theme}
              </strong>
            </span>
            <Button variant="outline" onClick={toggleTheme}>
              {theme === 'light' ? (
                <>
                  <Moon className="h-4 w-4" strokeWidth={1.75} />
                  Switch to Dark
                </>
              ) : (
                <>
                  <Sun className="h-4 w-4" strokeWidth={1.75} />
                  Switch to Light
                </>
              )}
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
            <CardTitle className="text-base font-semibold">Data Export</CardTitle>
            <CardDescription>
              Download a full backup of your syllabus progress and metrics.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-2.5 p-5">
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
              Export Progress (CSV)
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
              Export Report (PDF)
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
