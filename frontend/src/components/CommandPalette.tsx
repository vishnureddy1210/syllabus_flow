import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from "@clerk/react"
import {
  BarChart3,
  BookOpen,
  CalendarDays,
  Clock,
  Download,
  FileText,
  LayoutDashboard,
  Loader2,
  Moon,
  RotateCcw,
  Search,
  Settings,
  Sun,
  Upload,
} from 'lucide-react'
import { useFocusTimer } from '../contexts/FocusTimerContext'
import { useTheme } from '../context/ThemeContext'
import { analyticsService } from '../services/analytics'
import { progressService } from '../services/progress'
import type { SearchTopicItem } from '../types/progress'
import { Badge } from './ui/badge'

interface PaletteItem {
  id: string
  group: 'Navigation' | 'Actions' | 'Topics'
  label: string
  hint?: string
  badge?: string
  icon: typeof LayoutDashboard
  onSelect: () => void
}

interface CommandPaletteProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const { getToken } = useAuth()
  const navigate = useNavigate()
  const { theme, toggleTheme } = useTheme()
  const { openTimer } = useFocusTimer()

  const [query, setQuery] = useState('')
  const [topics, setTopics] = useState<SearchTopicItem[]>([])
  const [searching, setSearching] = useState(false)
  const [activeIndex, setActiveIndex] = useState(0)
  const inputRef = useRef<HTMLInputElement | null>(null)

  // Global Ctrl+K / Cmd+K shortcut
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        onOpenChange(!open)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onOpenChange])

  // Reset & focus input when opened
  useEffect(() => {
    if (open) {
      setQuery('')
      setTopics([])
      setActiveIndex(0)
      window.setTimeout(() => inputRef.current?.focus(), 10)
    }
  }, [open])

  // Debounced (250ms) live topic search
  useEffect(() => {
    const trimmed = query.trim()
    if (!open || trimmed.length < 2) {
      setTopics([])
      setSearching(false)
      return
    }

    let cancelled = false
    setSearching(true)
    const timer = window.setTimeout(async () => {
      try {
        const token = await getToken()
        const res = await progressService.searchTopics({ q: trimmed, limit: 8 }, token)
        if (!cancelled) {
          setTopics(res.items)
          setActiveIndex(0)
        }
      } catch {
        if (!cancelled) setTopics([])
      } finally {
        if (!cancelled) setSearching(false)
      }
    }, 250)

    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [open, query, getToken])

  const closeAndRun = useCallback(
    (fn: () => void) => {
      onOpenChange(false)
      fn()
    },
    [onOpenChange],
  )

  const runExport = useCallback(
    async (format: 'csv' | 'pdf') => {
      onOpenChange(false)
      try {
        const token = await getToken()
        await analyticsService.exportReport(format, token)
      } catch {
        // Ignore silent export error from palette
      }
    },
    [getToken, onOpenChange],
  )

  const items = useMemo<PaletteItem[]>(() => {
    const q = query.trim().toLowerCase()

    const navItems: PaletteItem[] = (
      [
        {
          id: 'nav-dashboard',
          group: 'Navigation',
          label: 'Dashboard',
          hint: '/dashboard',
          icon: LayoutDashboard,
          onSelect: () => closeAndRun(() => navigate('/dashboard')),
        },
        {
          id: 'nav-syllabus',
          group: 'Navigation',
          label: 'My Syllabus',
          hint: '/syllabus',
          icon: BookOpen,
          onSelect: () => closeAndRun(() => navigate('/syllabus')),
        },
        {
          id: 'nav-planner',
          group: 'Navigation',
          label: 'Study Planner',
          hint: '/planner',
          icon: CalendarDays,
          onSelect: () => closeAndRun(() => navigate('/planner')),
        },
        {
          id: 'nav-revisions',
          group: 'Navigation',
          label: 'Revision Center',
          hint: '/revisions',
          icon: RotateCcw,
          onSelect: () => closeAndRun(() => navigate('/revisions')),
        },
        {
          id: 'nav-analytics',
          group: 'Navigation',
          label: 'Analytics',
          hint: '/analytics',
          icon: BarChart3,
          onSelect: () => closeAndRun(() => navigate('/analytics')),
        },
        {
          id: 'nav-documents',
          group: 'Navigation',
          label: 'Documents',
          hint: '/documents',
          icon: FileText,
          onSelect: () => closeAndRun(() => navigate('/documents')),
        },
        {
          id: 'nav-settings',
          group: 'Navigation',
          label: 'Settings',
          hint: '/settings',
          icon: Settings,
          onSelect: () => closeAndRun(() => navigate('/settings')),
        },
      ] satisfies PaletteItem[]
    ).filter((i) => !q || i.label.toLowerCase().includes(q))

    const actionItems: PaletteItem[] = (
      [
        {
          id: 'act-upload',
          group: 'Actions',
          label: 'Upload Syllabus',
          icon: Upload,
          onSelect: () => closeAndRun(() => navigate('/documents')),
        },
        {
          id: 'act-focus',
          group: 'Actions',
          label: 'Start Focus Timer',
          icon: Clock,
          onSelect: () => closeAndRun(() => openTimer()),
        },
        {
          id: 'act-theme',
          group: 'Actions',
          label: theme === 'light' ? 'Switch to Dark Theme' : 'Switch to Light Theme',
          icon: theme === 'light' ? Moon : Sun,
          onSelect: () => closeAndRun(() => toggleTheme()),
        },
        {
          id: 'act-csv',
          group: 'Actions',
          label: 'Export Progress CSV',
          icon: Download,
          onSelect: () => void runExport('csv'),
        },
        {
          id: 'act-pdf',
          group: 'Actions',
          label: 'Export Progress PDF',
          icon: Download,
          onSelect: () => void runExport('pdf'),
        },
      ] satisfies PaletteItem[]
    ).filter((i) => !q || i.label.toLowerCase().includes(q))

    const topicItems: PaletteItem[] = topics.map((t) => ({
      id: `topic-${t.id}`,
      group: 'Topics',
      label: t.title,
      badge: t.subject_name,
      icon: BookOpen,
      onSelect: () =>
        closeAndRun(() =>
          navigate(`/syllabus?subjectId=${t.subject_id}&topicId=${t.id}`),
        ),
    }))

    return [...topicItems, ...navItems, ...actionItems]
  }, [query, topics, theme, closeAndRun, navigate, openTimer, toggleTheme, runExport])

  useEffect(() => {
    if (activeIndex >= items.length) {
      setActiveIndex(Math.max(0, items.length - 1))
    }
  }, [items.length, activeIndex])

  if (!open) return null

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      onOpenChange(false)
      return
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIndex((prev) => (items.length === 0 ? 0 : (prev + 1) % items.length))
      return
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIndex((prev) =>
        items.length === 0 ? 0 : (prev - 1 + items.length) % items.length,
      )
      return
    }
    if (e.key === 'Enter' && items[activeIndex]) {
      e.preventDefault()
      items[activeIndex].onSelect()
    }
  }

  const groups: PaletteItem['group'][] = ['Topics', 'Navigation', 'Actions']

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-slate-950/40 px-4 pt-[14vh]"
      onClick={() => onOpenChange(false)}
      onKeyDown={handleKeyDown}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg overflow-hidden rounded-lg border border-slate-200 bg-white shadow-lg dark:border-slate-800 dark:bg-slate-900"
      >
        <div className="flex items-center gap-2.5 border-b border-slate-200 px-3.5 py-2.5 dark:border-slate-800">
          <Search className="h-4 w-4 shrink-0 text-slate-400" strokeWidth={1.75} />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search topics, navigate, or run an action..."
            className="w-full bg-transparent text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none dark:text-slate-100"
          />
          {searching && (
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-slate-400" strokeWidth={1.75} />
          )}
          <kbd className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-medium text-slate-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400">
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2">
          {items.length === 0 ? (
            <p className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">
              No matching commands or topics.
            </p>
          ) : (
            groups.map((group) => {
              const groupItems = items.filter((i) => i.group === group)
              if (groupItems.length === 0) return null
              return (
                <div key={group} className="mb-2 last:mb-0">
                  <p className="px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                    {group}
                  </p>
                  {groupItems.map((item) => {
                    const idx = items.indexOf(item)
                    const active = idx === activeIndex
                    const Icon = item.icon
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onMouseEnter={() => setActiveIndex(idx)}
                        onClick={item.onSelect}
                        className={`flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-2 text-left text-xs transition-colors ${
                          active
                            ? 'bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-slate-50'
                            : 'text-slate-700 hover:bg-slate-50 dark:text-slate-300 dark:hover:bg-slate-800/50'
                        }`}
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          <Icon className="h-4 w-4 shrink-0 text-slate-500" strokeWidth={1.75} />
                          <span className="truncate font-medium">{item.label}</span>
                        </div>
                        {item.badge && (
                          <Badge variant="secondary" className="shrink-0">
                            {item.badge}
                          </Badge>
                        )}
                        {item.hint && (
                          <span className="shrink-0 text-[11px] text-slate-400">
                            {item.hint}
                          </span>
                        )}
                      </button>
                    )
                  })}
                </div>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}
