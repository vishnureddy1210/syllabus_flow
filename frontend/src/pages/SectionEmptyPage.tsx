import { Layers } from 'lucide-react'

interface SectionEmptyPageProps {
  title: string
  description: string
  phaseLabel?: string
}

export function SectionEmptyPage({
  title,
  description,
  phaseLabel,
}: SectionEmptyPageProps) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
          {title}
        </h1>
        {phaseLabel && (
          <span className="inline-flex items-center rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700 dark:border-indigo-900/60 dark:bg-indigo-950/60 dark:text-indigo-300">
            {phaseLabel}
          </span>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white px-6 py-14 text-center dark:border-slate-800 dark:bg-slate-900">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300">
          <Layers className="h-6 w-6" />
        </div>
        <h2 className="mt-4 text-base font-semibold text-slate-900 dark:text-white">
          {title} is not configured yet
        </h2>
        <p className="mx-auto mt-2 max-w-md text-sm text-slate-600 dark:text-slate-400">
          {description}
        </p>
      </div>
    </div>
  )
}
