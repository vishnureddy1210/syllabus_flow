import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '@clerk/clerk-react'
import {
  AlertCircle,
  BookOpen,
  CopyPlus,
  Loader2,
} from 'lucide-react'
import { invalidateCache } from '../lib/swrCache'
import { sharingService } from '../services/sharing'
import type { SharedSyllabusOut, SharedTopicOut } from '../types/sharing'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'

function SharedTopicList({
  topics,
  depth = 0,
}: {
  topics: SharedTopicOut[]
  depth?: number
}) {
  if (topics.length === 0) return null
  return (
    <ul className={depth > 0 ? 'mt-1.5 space-y-1.5 border-l border-slate-200 pl-4 dark:border-slate-800' : 'space-y-1.5'}>
      {topics.map((t) => (
        <li key={t.id}>
          <div className="flex items-center justify-between gap-2 rounded-md py-1 text-sm text-slate-800 dark:text-slate-200">
            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate font-medium">{t.title}</span>
              {t.item_type !== 'topic' && (
                <Badge variant="outline" className="text-[10px]">
                  {t.item_type.replace('_', ' ')}
                </Badge>
              )}
            </div>
            {t.estimated_minutes != null && (
              <span className="shrink-0 text-xs text-slate-400 tabular-nums">
                {t.estimated_minutes}m
              </span>
            )}
          </div>
          {t.children.length > 0 && (
            <SharedTopicList topics={t.children} depth={depth + 1} />
          )}
        </li>
      ))}
    </ul>
  )
}

export function SharedSyllabusPage() {
  const { token: shareToken } = useParams<{ token: string }>()
  const { isSignedIn, getToken } = useAuth()
  const navigate = useNavigate()

  const [syllabus, setSyllabus] = useState<SharedSyllabusOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [cloning, setCloning] = useState(false)

  useEffect(() => {
    if (!shareToken) return
    let cancelled = false
    setLoading(true)
    setError(null)
    sharingService
      .getSharedSyllabus(shareToken)
      .then((data) => {
        if (!cancelled) setSyllabus(data)
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Shared syllabus not found')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [shareToken])

  const handleClone = async () => {
    if (!shareToken) return
    if (!isSignedIn) {
      navigate(`/sign-in?redirect_url=${encodeURIComponent(`/share/${shareToken}`)}`)
      return
    }
    setCloning(true)
    setError(null)
    try {
      const authToken = await getToken()
      const res = await sharingService.cloneSharedSyllabus(shareToken, authToken)
      invalidateCache('dashboard:', 'progress:', 'analytics:')
      navigate(`/syllabus?subjectId=${res.subject_id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to clone syllabus')
    } finally {
      setCloning(false)
    }
  }

  return (
    <div className="min-h-screen bg-[#FAFAFA] text-[#0F172A] dark:bg-slate-950 dark:text-slate-50">
      <header className="border-b border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-[#0F172A] text-white dark:bg-slate-100 dark:text-slate-900">
              <BookOpen className="h-[18px] w-[18px]" strokeWidth={1.75} />
            </div>
            <span className="text-sm font-semibold tracking-tight">SyllabusFlow</span>
            <Badge variant="secondary">Shared Template</Badge>
          </div>
          <Button onClick={() => void handleClone()} disabled={cloning || loading || !syllabus}>
            {cloning ? (
              <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
            ) : (
              <CopyPlus className="h-4 w-4" strokeWidth={1.75} />
            )}
            {isSignedIn ? 'Clone to My Workspace' : 'Sign in to Clone'}
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        {loading ? (
          <div className="space-y-4">
            <div className="h-10 w-64 animate-pulse rounded-lg bg-slate-200 dark:bg-slate-800" />
            <div className="h-48 animate-pulse rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900" />
          </div>
        ) : error || !syllabus ? (
          <Card>
            <CardContent className="flex items-center gap-3 p-6 text-sm text-red-700 dark:text-red-300">
              <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
              <span>{error || 'This shared syllabus link is invalid or has been revoked.'}</span>
            </CardContent>
          </Card>
        ) : (
          <>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
                  {syllabus.name}
                </h1>
                {syllabus.code && <Badge variant="outline">{syllabus.code}</Badge>}
              </div>
              <p className="mt-1 text-sm text-slate-500 dark:text-slate-400 tabular-nums">
                Read-only syllabus template · {syllabus.units.length} unit
                {syllabus.units.length === 1 ? '' : 's'}
              </p>
            </div>

            <div className="space-y-4">
              {syllabus.units.map((unit) => (
                <Card key={unit.id}>
                  <CardHeader className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
                    <CardTitle className="text-sm font-semibold">
                      Unit {unit.unit_number}: {unit.title}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-4 p-4">
                    {unit.topics.length > 0 && <SharedTopicList topics={unit.topics} />}
                    {unit.chapters.map((chap) => (
                      <div key={chap.id} className="space-y-2">
                        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                          {chap.chapter_number ? `Chapter ${chap.chapter_number}: ` : ''}
                          {chap.title}
                        </h3>
                        <SharedTopicList topics={chap.topics} />
                      </div>
                    ))}
                  </CardContent>
                </Card>
              ))}
            </div>
          </>
        )}
      </main>
    </div>
  )
}
