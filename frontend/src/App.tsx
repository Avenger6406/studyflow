import { useQueryClient } from '@tanstack/react-query';
import { LogOut } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router';
import { post } from './api/client';
import { useMe } from './api/hooks';
import type { User } from './api/types';
import { AppShell } from './components/AppShell';
import { Logo, PageSkeleton } from './components/ui';
import { AuthPage } from './pages/Auth';
import { HistoryPage } from './pages/History';
import { LandingPage } from './pages/Landing';
import { NotFoundPage } from './pages/NotFound';
import { SemesterPage } from './pages/Semester';
import { SettingsPage } from './pages/Settings';
import { ImportPage, SetupPage } from './pages/Setup';
import { TodayPage } from './pages/Today';

export function App() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/signin" element={<AuthPage mode="signin" />} />
      <Route path="/signup" element={<AuthPage mode="signup" />} />
      <Route element={<RequireUser />}>
        <Route element={<SetupLayout />}>
          <Route path="/setup" element={<SetupPage />} />
        </Route>
        <Route element={<RequireSetup />}>
          <Route path="/today" element={<TodayPage />} />
          <Route path="/semester" element={<SemesterPage />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

/** Signed-in pages. Anyone else goes to sign in and comes back afterwards. */
function RequireUser() {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <FullPageLoading />;
  if (!me.data) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/signin?next=${next}`} replace />;
  }
  return <Outlet context={me.data} />;
}

/** The planner needs a semester and courses first. */
function RequireSetup() {
  const me = useMe();
  const user = me.data as User;
  if (!user.onboarded) return <Navigate to="/setup" replace />;
  return <AppShell user={user} />;
}

function SetupLayout() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return (
    <div className="setup-layout">
      <header className="setup-bar">
        <Link to="/" className="brand">
          <Logo size={26} />
          StudyFlow
        </Link>
        <button
          className="btn ghost small"
          onClick={async () => {
            await post('/auth/logout').catch(() => undefined);
            client.clear();
            navigate('/', { replace: true });
          }}
        >
          <LogOut size={16} aria-hidden="true" />
          Sign out
        </button>
      </header>
      <main id="main">
        <Outlet />
      </main>
    </div>
  );
}

function FullPageLoading(): ReactNode {
  return (
    <div style={{ minHeight: '100dvh' }}>
      <PageSkeleton />
    </div>
  );
}
