import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  CalendarDays,
  CheckCircle2,
  Circle,
  Clock,
  FileText,
} from 'lucide-react'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'

const FEATURES = [
  {
    icon: FileText,
    title: 'AI Syllabus Extraction',
    description:
      'Upload PDFs, DOCX, or images to auto-extract subjects, units, and topics.',
  },
  {
    icon: CalendarDays,
    title: 'Study Planner & Focus',
    description:
      'Schedule study sessions, track overdue topics, and manage exam deadlines.',
  },
  {
    icon: BarChart3,
    title: 'Revision & Analytics',
    description:
      'Monitor completion trends, weak areas, and spaced revision queues.',
  },
]

const SAMPLE_TOPICS = [
  { title: 'Process States & Control Blocks', unit: 'Unit 1', status: 'Completed', done: true },
  { title: 'CPU Scheduling Algorithms', unit: 'Unit 1', status: 'In Progress', done: false },
  { title: 'Deadlocks & Banker’s Algorithm', unit: 'Unit 2', status: 'Needs Revision', done: false },
  { title: 'Virtual Memory & Page Replacement', unit: 'Unit 3', status: 'Not Started', done: false },
]

export function LandingPage() {
  return (
    <div className="min-h-[100dvh] overflow-x-hidden bg-[#FAFAFA] text-[#0F172A]">
      {/* Top Nav */}
      <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white/95 backdrop-blur-xs">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#0F172A] text-white">
              <BookOpen className="h-[18px] w-[18px]" strokeWidth={1.75} />
            </div>
            <span className="text-base font-semibold tracking-tight text-[#0F172A]">
              SyllabusFlow
            </span>
          </Link>

          <div className="flex items-center gap-2.5">
            <Link to="/sign-in">
              <Button variant="ghost" size="sm">
                Sign In
              </Button>
            </Link>
            <Link to="/sign-up">
              <Button size="sm">Get Started</Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 sm:px-6">
        {/* Hero Section */}
        <section className="py-16 text-center sm:py-24">
          <div className="mx-auto max-w-3xl space-y-5">
            <h1 className="text-3xl font-semibold tracking-tight text-[#0F172A] sm:text-5xl sm:leading-[1.12]">
              Turn any syllabus PDF into a structured study tracker
            </h1>
            <p className="mx-auto max-w-2xl text-base text-[#64748B] sm:text-lg">
              Upload a course syllabus once, verify the extracted hierarchy side-by-side with your document, and manage daily study plans, spaced revisions, and exam readiness in one calm workspace.
            </p>
            <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
              <Link to="/sign-up">
                <Button size="lg" className="gap-2">
                  Get Started Free
                  <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
                </Button>
              </Link>
              <Link to="/sign-in">
                <Button variant="outline" size="lg">
                  Sign In
                </Button>
              </Link>
            </div>
          </div>
        </section>

        {/* Feature Highlights */}
        <section className="grid gap-4 pb-16 md:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, description }) => (
            <Card key={title} className="border-[#E2E8F0] bg-white shadow-none">
              <CardContent className="space-y-3 p-6">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#E2E8F0] bg-[#FAFAFA] text-[#0F172A]">
                  <Icon className="h-4 w-4" strokeWidth={1.75} />
                </div>
                <h2 className="text-base font-semibold tracking-tight text-[#0F172A]">
                  {title}
                </h2>
                <p className="text-sm leading-relaxed text-[#64748B]">
                  {description}
                </p>
              </CardContent>
            </Card>
          ))}
        </section>

        {/* Product Preview Block */}
        <section className="pb-20">
          <div className="overflow-hidden rounded-xl border border-[#E2E8F0] bg-white">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] bg-[#FAFAFA] px-5 py-3">
              <div className="flex items-center gap-2 text-xs font-medium text-[#64748B]">
                <BookOpen className="h-4 w-4 text-[#0F172A]" strokeWidth={1.75} />
                <span className="text-[#0F172A]">Operating Systems (CS301)</span>
                <span>/</span>
                <span>Semester Progress</span>
              </div>
              <Badge variant="secondary" className="tabular-nums">
                62.5% complete
              </Badge>
            </div>

            <div className="grid gap-6 p-5 sm:p-6 lg:grid-cols-3">
              {/* Left stats preview */}
              <div className="space-y-4">
                <div className="rounded-lg border border-[#E2E8F0] bg-[#FAFAFA] p-4">
                  <p className="text-xs font-medium uppercase tracking-wider text-[#64748B]">
                    Overall Completion
                  </p>
                  <p className="mt-1.5 text-3xl font-semibold tracking-tight tabular-nums text-[#0F172A]">
                    62.5%
                  </p>
                  <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-200">
                    <div className="h-full w-[62.5%] rounded-full bg-[#0F172A]" />
                  </div>
                  <p className="mt-2 text-xs text-[#64748B] tabular-nums">
                    15 of 24 topics completed
                  </p>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg border border-[#E2E8F0] bg-white p-3">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-[#64748B]">
                      Revisions Due
                    </p>
                    <p className="mt-1 text-xl font-semibold tabular-nums text-[#0F172A]">
                      3
                    </p>
                  </div>
                  <div className="rounded-lg border border-[#E2E8F0] bg-white p-3">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-[#64748B]">
                      Next Exam
                    </p>
                    <p className="mt-1 flex items-center gap-1 text-xl font-semibold tabular-nums text-[#0F172A]">
                      <Clock className="h-4 w-4 text-[#64748B]" strokeWidth={1.75} />
                      9d
                    </p>
                  </div>
                </div>
              </div>

              {/* Right topic list preview */}
              <div className="rounded-lg border border-[#E2E8F0] lg:col-span-2">
                <div className="border-b border-[#E2E8F0] px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                  Sample Topic Tracker
                </div>
                <div className="divide-y divide-[#E2E8F0]">
                  {SAMPLE_TOPICS.map((topic) => (
                    <div
                      key={topic.title}
                      className="flex items-center justify-between gap-3 px-4 py-3 text-sm"
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        {topic.done ? (
                          <CheckCircle2
                            className="h-4 w-4 shrink-0 text-emerald-600"
                            strokeWidth={1.75}
                          />
                        ) : (
                          <Circle
                            className="h-4 w-4 shrink-0 text-slate-300"
                            strokeWidth={1.75}
                          />
                        )}
                        <div className="min-w-0">
                          <p
                            className={`truncate font-medium ${
                              topic.done
                                ? 'text-[#64748B] line-through'
                                : 'text-[#0F172A]'
                            }`}
                          >
                            {topic.title}
                          </p>
                          <p className="text-xs text-[#64748B]">{topic.unit}</p>
                        </div>
                      </div>
                      <Badge
                        variant={
                          topic.status === 'Completed'
                            ? 'success'
                            : topic.status === 'In Progress'
                              ? 'info'
                              : topic.status === 'Needs Revision'
                                ? 'warning'
                                : 'secondary'
                        }
                        className="shrink-0"
                      >
                        {topic.status}
                      </Badge>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Minimal Footer */}
      <footer className="border-t border-[#E2E8F0] bg-white">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-4 py-6 text-xs text-[#64748B] sm:flex-row sm:px-6">
          <div className="flex items-center gap-2 font-medium text-[#0F172A]">
            <BookOpen className="h-4 w-4" strokeWidth={1.75} />
            <span>SyllabusFlow</span>
          </div>
          <div className="flex items-center gap-4">
            <a
              href="https://github.com"
              target="_blank"
              rel="noreferrer"
              className="hover:text-[#0F172A]"
            >
              GitHub
            </a>
            <span>© {new Date().getFullYear()} SyllabusFlow</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
