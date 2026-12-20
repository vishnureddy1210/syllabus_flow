import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { UserButton } from "@clerk/react"
import {
  BarChart3,
  BookOpen,
  CalendarDays,
  ChevronRight,
  FileText,
  LayoutDashboard,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  RotateCcw,
  Search,
  Settings,
  Sun,
} from 'lucide-react'
import { useTheme } from '../../context/ThemeContext'
import { FocusTimerProvider } from '../../contexts/FocusTimerContext'
import { cn } from '../../lib/utils'
import { CommandPalette } from '../CommandPalette'
import { FocusTimerWidget } from '../FocusTimerWidget'
import { Button } from '../ui/button'
import { Separator } from '../ui/separator'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '../ui/sheet'

interface NavItem {
  to: string
  label: string
  icon: typeof LayoutDashboard
  end?: boolean
}

const NAV_ITEMS: NavItem[] = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/syllabus', label: 'My Syllabus', icon: BookOpen },
  { to: '/planner', label: 'Study Planner', icon: CalendarDays },
  { to: '/revisions', label: 'Revision Center', icon: RotateCcw },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/documents', label: 'Documents', icon: FileText },
  { to: '/settings', label: 'Settings', icon: Settings },
]

function getBreadcrumbs(pathname: string): { label: string; to?: string }[] {
  if (pathname === '/dashboard' || pathname === '/') {
    return [{ label: 'Workspace' }, { label: 'Dashboard' }]
  }
  if (/^\/documents\/[^/]+\/review/.test(pathname)) {
    return [
      { label: 'Documents', to: '/documents' },
      { label: 'Review Syllabus' },
    ]
  }
  const match = NAV_ITEMS.find((item) => item.to !== '/dashboard' && pathname.startsWith(item.to))
  if (match) {
    return [{ label: 'Workspace', to: '/dashboard' }, { label: match.label }]
  }
  return [{ label: 'Workspace', to: '/dashboard' }]
}

function SidebarNav({
  collapsed = false,
  onNavigate,
}: {
  collapsed?: boolean
  onNavigate?: () => void
}) {
  return (
    <nav
      className={cn(
        'flex-1 space-y-0.5 overflow-y-auto py-3',
        collapsed ? 'px-2' : 'px-3',
      )}
      aria-label="Main navigation"
    >
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          title={collapsed ? label : undefined}
          aria-label={label}
          className={({ isActive }) =>
            cn(
              'flex min-h-[44px] md:min-h-0 items-center rounded-lg py-2 text-sm transition-colors',
              collapsed ? 'justify-center px-2' : 'gap-2.5 px-2.5',
              isActive
                ? 'bg-slate-100 font-medium text-slate-900 dark:bg-slate-800 dark:text-slate-50'
                : 'font-medium text-[#64748B] hover:bg-slate-50/80 hover:text-[#0F172A] dark:text-slate-400 dark:hover:bg-slate-800/50 dark:hover:text-slate-100',
            )
          }
        >
          <Icon className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          {!collapsed && <span className="truncate">{label}</span>}
        </NavLink>
      ))}
    </nav>
  )
}

const SIDEBAR_COLLAPSED_KEY = 'syllabusflow_sidebar_collapsed'

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [commandOpen, setCommandOpen] = useState(false)
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === 'true'
    } catch {
      return false
    }
  })
  const { theme, toggleTheme } = useTheme()
  const location = useLocation()

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, String(next))
      } catch {
        // Ignore storage errors
      }
      return next
    })
  }

  const breadcrumbs = getBreadcrumbs(location.pathname)

  return (
    <FocusTimerProvider>
      <div className="min-h-[100dvh] overflow-x-hidden bg-[#FAFAFA] text-[#0F172A] dark:bg-slate-950 dark:text-slate-50">
        {/* Desktop Fixed Sidebar */}
        <aside
          className={cn(
            'hidden md:fixed md:inset-y-0 md:left-0 md:z-30 md:flex md:flex-col md:border-r md:border-[#E2E8F0] md:bg-white md:transition-[width] md:duration-150 dark:md:border-slate-800 dark:md:bg-slate-900',
            collapsed ? 'md:w-16' : 'md:w-64',
          )}
        >
          <div
            className={cn(
              'flex h-14 items-center border-b border-[#E2E8F0] dark:border-slate-800',
              collapsed ? 'justify-center px-2' : 'justify-between px-4',
            )}
          >
            <Link
              to="/dashboard"
              className="flex min-w-0 items-center gap-2.5"
              title={collapsed ? 'SyllabusFlow' : undefined}
            >
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#0F172A] text-white dark:bg-slate-100 dark:text-slate-900">
                <BookOpen className="h-[18px] w-[18px]" strokeWidth={1.75} />
              </div>
              {!collapsed && (
                <span className="truncate text-sm font-semibold tracking-tight text-[#0F172A] dark:text-slate-50">
                  SyllabusFlow
                </span>
              )}
            </Link>
            {!collapsed && (
              <Button
                variant="ghost"
                size="icon"
                onClick={toggleCollapsed}
                title="Collapse sidebar"
                aria-label="Collapse sidebar"
                className="h-7 w-7 shrink-0 text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
              >
                <PanelLeftClose className="h-4 w-4" strokeWidth={1.75} />
              </Button>
            )}
          </div>

          <SidebarNav collapsed={collapsed} />

          <Separator />
          <div
            className={cn(
              'flex items-center py-2.5',
              collapsed ? 'justify-center px-2' : 'justify-between px-4',
            )}
          >
            {!collapsed ? (
              <p className="truncate text-[11px] font-medium text-[#64748B] dark:text-slate-400">
                Academic Workspace
              </p>
            ) : (
              <Button
                variant="ghost"
                size="icon"
                onClick={toggleCollapsed}
                title="Expand sidebar"
                aria-label="Expand sidebar"
                className="h-7 w-7 text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
              >
                <PanelLeftOpen className="h-4 w-4" strokeWidth={1.75} />
              </Button>
            )}
          </div>
        </aside>

        {/* Mobile Sheet Drawer (<768px) */}
        <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
          <SheetContent side="left" className="p-0">
            <SheetHeader>
              <SheetTitle className="flex items-center gap-2.5">
                <div className="flex h-6 w-6 items-center justify-center rounded-md bg-[#0F172A] text-white dark:bg-slate-100 dark:text-slate-900">
                  <BookOpen className="h-4 w-4" strokeWidth={1.75} />
                </div>
                <span>SyllabusFlow</span>
              </SheetTitle>
            </SheetHeader>
            <SidebarNav onNavigate={() => setMobileOpen(false)} />
          </SheetContent>
        </Sheet>

        {/* Main Content Area */}
        <div
          className={cn(
            'flex min-h-[100dvh] flex-col transition-[padding] duration-150',
            collapsed ? 'md:pl-16' : 'md:pl-64',
          )}
        >
          <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-[#E2E8F0] bg-white/95 px-4 dark:border-slate-800 dark:bg-slate-900/95 sm:px-6">
            <div className="flex min-w-0 items-center gap-2.5">
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setMobileOpen(true)}
                className="min-h-[44px] min-w-[44px] md:hidden"
                aria-label="Open navigation menu"
              >
                <Menu className="h-4 w-4" strokeWidth={1.75} />
              </Button>

              <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-xs">
                {breadcrumbs.map((crumb, idx) => (
                  <span key={crumb.label} className="flex min-w-0 items-center gap-1.5">
                    {idx > 0 && (
                      <ChevronRight
                        className="h-3.5 w-3.5 shrink-0 text-[#64748B]"
                        strokeWidth={1.75}
                      />
                    )}
                    {crumb.to ? (
                      <Link
                        to={crumb.to}
                        className="truncate text-[#64748B] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-slate-100"
                      >
                        {crumb.label}
                      </Link>
                    ) : (
                      <span className="truncate font-medium text-[#0F172A] dark:text-slate-100">
                        {crumb.label}
                      </span>
                    )}
                  </span>
                ))}
              </nav>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setCommandOpen(true)}
                className="hidden h-8 gap-2 px-2.5 text-xs text-[#64748B] sm:inline-flex dark:text-slate-400"
              >
                <Search className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Search or jump...</span>
                <kbd className="rounded border border-slate-200 bg-slate-50 px-1 py-0.5 text-[10px] font-medium text-slate-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400">
                  Ctrl K
                </kbd>
              </Button>
              <Button
                variant="outline"
                size="icon"
                onClick={() => setCommandOpen(true)}
                className="sm:hidden"
                aria-label="Open command palette"
              >
                <Search className="h-4 w-4" strokeWidth={1.75} />
              </Button>

              <Button
                variant="outline"
                size="icon"
                onClick={toggleTheme}
                aria-label={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
                title={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
              >
                {theme === 'light' ? (
                  <Moon className="h-4 w-4" strokeWidth={1.75} />
                ) : (
                  <Sun className="h-4 w-4" strokeWidth={1.75} />
                )}
              </Button>

              <UserButton />
            </div>
          </header>

          <main className="flex-1 overflow-x-hidden">
            <div
              key={location.pathname}
              className="animate-in fade-in duration-150 ease-out mx-auto max-w-7xl px-4 py-6 sm:px-6"
            >
              <Outlet />
            </div>
          </main>
        </div>
      </div>
      <CommandPalette open={commandOpen} onOpenChange={setCommandOpen} />
      <FocusTimerWidget />
    </FocusTimerProvider>
  );
}
