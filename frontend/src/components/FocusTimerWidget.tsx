import { useEffect, useState } from 'react'
import { useAuth } from '@clerk/clerk-react'
import {
  Check,
  CheckCircle2,
  Clock,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  X,
} from 'lucide-react'
import { useFocusTimer, type FocusMode } from '../contexts/FocusTimerContext'
import { progressService } from '../services/progress'
import type { SearchTopicItem } from '../types/progress'
import { Button } from './ui/button'
import { Input, Select } from './ui/input'

function formatCountdown(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function FocusTimerWidget() {
  const { getToken } = useAuth()
  const {
    isOpen,
    isRunning,
    mode,
    customMinutes,
    totalSeconds,
    remainingSeconds,
    elapsedMinutes,
    topic,
    logging,
    toastMessage,
    errorMessage,
    closeTimer,
    setTopic,
    setMode,
    togglePause,
    resetTimer,
    finishAndLog,
    dismissToast,
  } = useFocusTimer()

  const [topicsList, setTopicsList] = useState<SearchTopicItem[]>([])
  const [customInput, setCustomInput] = useState(String(customMinutes))

  useEffect(() => {
    setCustomInput(String(customMinutes))
  }, [customMinutes])

  useEffect(() => {
    if (!isOpen || topic || topicsList.length > 0) return
    let cancelled = false
    const loadTopics = async () => {
      try {
        const token = await getToken()
        const res = await progressService.searchTopics({ limit: 100 }, token)
        if (!cancelled) setTopicsList(res.items)
      } catch {
        // Ignore silent topic list fetch failure
      }
    }
    void loadTopics()
    return () => {
      cancelled = true
    }
  }, [isOpen, topic, topicsList.length, getToken])

  if (!isOpen && !isRunning && !toastMessage) {
    return null
  }

  const progressPct =
    totalSeconds > 0
      ? Math.min(100, Math.round(((totalSeconds - remainingSeconds) / totalSeconds) * 100))
      : 0

  return (
    <div className="fixed bottom-4 right-4 z-40 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2">
      {toastMessage && (
        <div className="flex items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-xs text-emerald-800 shadow-sm dark:border-emerald-900/60 dark:bg-emerald-950/90 dark:text-emerald-200">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            <span>{toastMessage}</span>
          </div>
          <button
            type="button"
            onClick={dismissToast}
            aria-label="Dismiss notification"
            className="text-emerald-600 hover:text-emerald-900 dark:text-emerald-300"
          >
            <X className="h-3.5 w-3.5" strokeWidth={1.75} />
          </button>
        </div>
      )}

      {(isOpen || isRunning) && (
        <div className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div className="h-1 w-full bg-slate-100 dark:bg-slate-800">
            <div
              className="h-full bg-slate-900 transition-[width] duration-300 dark:bg-slate-100"
              style={{ width: `${progressPct}%` }}
            />
          </div>

          <div className="space-y-3 p-3.5">
            {/* Header */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-900 dark:text-slate-100">
                <Clock className="h-4 w-4 text-slate-500" strokeWidth={1.75} />
                <span>Focus Timer</span>
              </div>
              <button
                type="button"
                onClick={closeTimer}
                aria-label="Minimize timer"
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </button>
            </div>

            {/* Mode Selector */}
            <div className="grid grid-cols-3 gap-1 rounded-md border border-slate-200 bg-[#FAFAFA] p-0.5 text-[11px] dark:border-slate-800 dark:bg-slate-950">
              {(
                [
                  { id: 'pomodoro', label: '25m' },
                  { id: 'deep_work', label: '50m' },
                  { id: 'custom', label: 'Custom' },
                ] as { id: FocusMode; label: string }[]
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setMode(m.id)}
                  className={`rounded py-1 font-medium transition-colors ${
                    mode === m.id
                      ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                      : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {mode === 'custom' && !isRunning && (
              <div className="flex items-center gap-2">
                <Input
                  type="number"
                  min={1}
                  max={240}
                  value={customInput}
                  onChange={(e) => setCustomInput(e.target.value)}
                  className="h-7 text-xs tabular-nums"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setMode('custom', Math.max(1, Math.min(240, Number(customInput) || 15)))
                  }
                  className="h-7 px-2.5 text-xs"
                >
                  Set
                </Button>
              </div>
            )}

            {/* Countdown + Topic */}
            <div className="flex items-center justify-between gap-3">
              <span className="text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
                {formatCountdown(remainingSeconds)}
              </span>
              <div className="min-w-0 flex-1 text-right">
                {topic ? (
                  <>
                    <p className="truncate text-xs font-medium text-slate-900 dark:text-slate-100">
                      {topic.title}
                    </p>
                    {topic.subjectName && (
                      <p className="truncate text-[11px] text-slate-500 dark:text-slate-400">
                        {topic.subjectName}
                      </p>
                    )}
                  </>
                ) : (
                  <Select
                    value=""
                    onChange={(e) => {
                      const found = topicsList.find((t) => t.id === e.target.value)
                      if (found) {
                        setTopic({
                          id: found.id,
                          title: found.title,
                          subjectName: found.subject_name,
                        })
                      }
                    }}
                    className="h-7 text-xs"
                  >
                    <option value="">Attach topic...</option>
                    {topicsList.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.subject_name} — {t.title}
                      </option>
                    ))}
                  </Select>
                )}
              </div>
            </div>

            {errorMessage && (
              <p className="text-[11px] text-red-600 dark:text-red-400">{errorMessage}</p>
            )}

            {/* Controls */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  onClick={togglePause}
                  className="h-8 px-3 text-xs"
                >
                  {isRunning ? (
                    <>
                      <Pause className="h-3.5 w-3.5" strokeWidth={1.75} />
                      Pause
                    </>
                  ) : (
                    <>
                      <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
                      Start
                    </>
                  )}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="icon"
                  onClick={resetTimer}
                  aria-label="Reset timer"
                  className="h-8 w-8"
                >
                  <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
                </Button>
              </div>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void finishAndLog()}
                disabled={logging || elapsedMinutes < 1 || !topic}
                className="h-8 px-2.5 text-xs"
              >
                {logging ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} />
                ) : (
                  <Check className="h-3.5 w-3.5" strokeWidth={1.75} />
                )}
                Finish &amp; Log
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
