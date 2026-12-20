import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'

interface ColdStartNoticeProps {
  active: boolean
  delayMs?: number
}

/**
 * Displays a subtle, delayed cold-start notice if an initial API fetch
 * is still pending after 3.5 seconds (e.g. Render free-tier wake-up).
 */
export function ColdStartNotice({ active, delayMs = 3500 }: ColdStartNoticeProps) {
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    if (!active) {
      setVisible(false)
      return
    }
    const timer = window.setTimeout(() => {
      setVisible(true)
    }, delayMs)
    return () => {
      window.clearTimeout(timer)
      setVisible(false)
    }
  }, [active, delayMs])

  if (!active && !visible) return null

  return (
    <div
      aria-live="polite"
      className={`flex items-center justify-center gap-2 py-2 text-xs text-[#64748B] transition-opacity duration-300 dark:text-slate-400 ${
        visible ? 'opacity-100' : 'pointer-events-none opacity-0'
      }`}
    >
      <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-400" strokeWidth={1.75} />
      <span>Waking up backend server… this can take a few seconds on first load.</span>
    </div>
  )
}
