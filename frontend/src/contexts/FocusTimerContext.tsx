import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { useAuth } from '@clerk/clerk-react'
import { invalidateCache } from '../lib/swrCache'
import { plannerService } from '../services/planner'

export type FocusMode = 'pomodoro' | 'deep_work' | 'custom'

export interface FocusTopic {
  id: string
  title: string
  subjectName?: string | null
}

interface FocusTimerContextValue {
  isOpen: boolean
  isRunning: boolean
  mode: FocusMode
  customMinutes: number
  totalSeconds: number
  remainingSeconds: number
  elapsedMinutes: number
  topic: FocusTopic | null
  logging: boolean
  toastMessage: string | null
  errorMessage: string | null
  openTimer: (topic?: FocusTopic | null) => void
  closeTimer: () => void
  startTopicFocus: (topic: FocusTopic, mode?: FocusMode) => void
  setTopic: (topic: FocusTopic | null) => void
  setMode: (mode: FocusMode, customMins?: number) => void
  togglePause: () => void
  resetTimer: () => void
  finishAndLog: () => Promise<void>
  dismissToast: () => void
}

const MODE_MINUTES: Record<Exclude<FocusMode, 'custom'>, number> = {
  pomodoro: 25,
  deep_work: 50,
}

const FocusTimerContext = createContext<FocusTimerContextValue | null>(null)

export function FocusTimerProvider({ children }: { children: ReactNode }) {
  const { getToken } = useAuth()

  const [isOpen, setIsOpen] = useState(false)
  const [isRunning, setIsRunning] = useState(false)
  const [mode, setModeState] = useState<FocusMode>('pomodoro')
  const [customMinutes, setCustomMinutes] = useState(15)
  const [totalSeconds, setTotalSeconds] = useState(25 * 60)
  const [remainingSeconds, setRemainingSeconds] = useState(25 * 60)
  const [topic, setTopic] = useState<FocusTopic | null>(null)
  const [logging, setLogging] = useState(false)
  const [toastMessage, setToastMessage] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const autoCompletedRef = useRef(false)

  const getDurationSeconds = useCallback(
    (m: FocusMode, customMins: number) => {
      if (m === 'custom') return Math.max(1, Math.min(240, customMins)) * 60
      return MODE_MINUTES[m] * 60
    },
    [],
  )

  const finishAndLog = useCallback(async () => {
    const elapsedSec = totalSeconds - remainingSeconds
    const mins = Math.max(1, Math.round(elapsedSec / 60))
    if (elapsedSec < 60) {
      setErrorMessage('Run the timer for at least 1 minute before logging.')
      return
    }
    if (!topic) {
      setErrorMessage('Select a topic to log this focus session.')
      return
    }

    setLogging(true)
    setErrorMessage(null)
    setIsRunning(false)
    try {
      const token = await getToken()
      await plannerService.logFocusSession(
        {
          topic_id: topic.id,
          duration_minutes: mins,
          notes: `${mode === 'deep_work' ? 'Deep Work' : mode === 'pomodoro' ? 'Pomodoro' : 'Custom'} focus session`,
        },
        token,
      )
      invalidateCache('dashboard:', 'analytics:', 'progress:', 'planner:')
      setToastMessage(`Logged ${mins}m focus session on "${topic.title}".`)
      setRemainingSeconds(totalSeconds)
      autoCompletedRef.current = false
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Failed to log focus session')
    } finally {
      setLogging(false)
    }
  }, [getToken, mode, remainingSeconds, topic, totalSeconds])

  // Global 1-second tick
  useEffect(() => {
    if (!isRunning) return
    const timer = window.setInterval(() => {
      setRemainingSeconds((prev) => {
        if (prev <= 1) {
          setIsRunning(false)
          return 0
        }
        return prev - 1
      })
    }, 1000)
    return () => window.clearInterval(timer)
  }, [isRunning])

  // Auto-log when countdown hits 0
  useEffect(() => {
    if (remainingSeconds === 0 && !isRunning && !autoCompletedRef.current) {
      autoCompletedRef.current = true
      if (topic) {
        void finishAndLog()
      } else {
        setToastMessage('Focus timer finished. Select a topic and click Finish & Log.')
      }
    }
  }, [remainingSeconds, isRunning, topic, finishAndLog])

  const openTimer = useCallback((nextTopic?: FocusTopic | null) => {
    if (nextTopic !== undefined) {
      setTopic(nextTopic)
    }
    setErrorMessage(null)
    setIsOpen(true)
  }, [])

  const closeTimer = useCallback(() => {
    setIsOpen(false)
    setErrorMessage(null)
  }, [])

  const setMode = useCallback(
    (nextMode: FocusMode, customMins?: number) => {
      const nextCustom = customMins ?? customMinutes
      if (customMins !== undefined) {
        setCustomMinutes(nextCustom)
      }
      const nextTotal = getDurationSeconds(nextMode, nextCustom)
      setModeState(nextMode)
      setTotalSeconds(nextTotal)
      setRemainingSeconds(nextTotal)
      setIsRunning(false)
      setErrorMessage(null)
      autoCompletedRef.current = false
    },
    [customMinutes, getDurationSeconds],
  )

  const startTopicFocus = useCallback(
    (nextTopic: FocusTopic, nextMode?: FocusMode) => {
      const targetMode = nextMode ?? mode
      const nextTotal = getDurationSeconds(targetMode, customMinutes)
      setTopic(nextTopic)
      setModeState(targetMode)
      setTotalSeconds(nextTotal)
      setRemainingSeconds(nextTotal)
      setIsOpen(true)
      setIsRunning(true)
      setErrorMessage(null)
      setToastMessage(null)
      autoCompletedRef.current = false
    },
    [customMinutes, getDurationSeconds, mode],
  )

  const togglePause = useCallback(() => {
    setErrorMessage(null)
    if (remainingSeconds === 0) {
      setRemainingSeconds(totalSeconds)
      autoCompletedRef.current = false
    }
    setIsRunning((prev) => !prev)
  }, [remainingSeconds, totalSeconds])

  const resetTimer = useCallback(() => {
    setIsRunning(false)
    setRemainingSeconds(totalSeconds)
    setErrorMessage(null)
    autoCompletedRef.current = false
  }, [totalSeconds])

  const dismissToast = useCallback(() => {
    setToastMessage(null)
  }, [])

  const elapsedMinutes = Math.floor((totalSeconds - remainingSeconds) / 60)

  return (
    <FocusTimerContext.Provider
      value={{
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
        openTimer,
        closeTimer,
        startTopicFocus,
        setTopic,
        setMode,
        togglePause,
        resetTimer,
        finishAndLog,
        dismissToast,
      }}
    >
      {children}
    </FocusTimerContext.Provider>
  )
}

export function useFocusTimer(): FocusTimerContextValue {
  const ctx = useContext(FocusTimerContext)
  if (!ctx) {
    throw new Error('useFocusTimer must be used within FocusTimerProvider')
  }
  return ctx
}
