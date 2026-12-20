import { lazy, Suspense } from 'react'
import { ClerkProvider, RedirectToSignIn, SignIn, SignUp, Show } from "@clerk/react";
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ThemeProvider } from './context/ThemeContext'
import { AppLayout } from './layouts/AppLayout'

const LandingPage = lazy(() =>
  import('./pages/LandingPage').then((m) => ({ default: m.LandingPage })),
)
const DashboardPage = lazy(() =>
  import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })),
)
const MySyllabusPage = lazy(() =>
  import('./pages/MySyllabusPage').then((m) => ({ default: m.MySyllabusPage })),
)
const StudyPlannerPage = lazy(() =>
  import('./pages/StudyPlannerPage').then((m) => ({ default: m.StudyPlannerPage })),
)
const RevisionCenterPage = lazy(() =>
  import('./pages/RevisionCenterPage').then((m) => ({ default: m.RevisionCenterPage })),
)
const AnalyticsPage = lazy(() =>
  import('./pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage })),
)
const DocumentsPage = lazy(() =>
  import('./pages/DocumentsPage').then((m) => ({ default: m.DocumentsPage })),
)
const SyllabusReviewPage = lazy(() =>
  import('./pages/SyllabusReviewPage').then((m) => ({ default: m.SyllabusReviewPage })),
)
const SettingsPage = lazy(() =>
  import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })),
)

function RouteFallback() {
  return (
    <div className="space-y-4">
      <div className="h-8 w-48 animate-pulse rounded-lg bg-slate-200 dark:bg-slate-800" />
      <div className="h-40 animate-pulse rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900" />
    </div>
  )
}

const clerkPublishableKey = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY

function ProtectedApp() {
  return (
    <>
      <Show when="signed-in">
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/syllabus" element={<MySyllabusPage />} />
              <Route path="/planner" element={<StudyPlannerPage />} />
              <Route path="/revisions" element={<RevisionCenterPage />} />
              <Route path="/analytics" element={<AnalyticsPage />} />
              <Route path="/documents" element={<DocumentsPage />} />
              <Route path="/documents/:documentId/review" element={<SyllabusReviewPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Route>
          </Routes>
        </Suspense>
      </Show>
      <Show when="signed-out">
        <RedirectToSignIn />
      </Show>
    </>
  );
}

export function App() {
  if (!clerkPublishableKey) {
    return (
      <ThemeProvider>
        <div className="flex min-h-[100dvh] items-center justify-center overflow-x-hidden bg-slate-50 p-6 dark:bg-slate-950">
          <div className="max-w-md rounded-xl border border-slate-200 bg-white p-6 text-center dark:border-slate-800 dark:bg-slate-900">
            <h1 className="text-lg font-semibold text-slate-900 dark:text-white">
              Clerk Configuration Required
            </h1>
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
              Set <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs dark:bg-slate-800">VITE_CLERK_PUBLISHABLE_KEY</code> in{' '}
              <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs dark:bg-slate-800">frontend/.env</code> to enable authentication.
            </p>
          </div>
        </div>
      </ThemeProvider>
    )
  }

  return (
    <ClerkProvider publishableKey={clerkPublishableKey}>
      <ThemeProvider>
        <BrowserRouter>
          <Routes>
            <Route
              path="/sign-in/*"
              element={
                <div className="flex min-h-[100dvh] items-center justify-center overflow-x-hidden bg-slate-50 px-4 py-8 dark:bg-slate-950">
                  <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" />
                </div>
              }
            />
            <Route
              path="/sign-up/*"
              element={
                <div className="flex min-h-[100dvh] items-center justify-center overflow-x-hidden bg-slate-50 px-4 py-8 dark:bg-slate-950">
                  <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" />
                </div>
              }
            />
            <Route
              path="/"
              element={
                <>
                  <Show when="signed-in">
                    <Navigate to="/dashboard" replace />
                  </Show>
                  <Show when="signed-out">
                    <Suspense fallback={<RouteFallback />}>
                      <LandingPage />
                    </Suspense>
                  </Show>
                </>
              }
            />
            <Route path="/*" element={<ProtectedApp />} />
          </Routes>
        </BrowserRouter>
      </ThemeProvider>
    </ClerkProvider>
  )
}

export default App
