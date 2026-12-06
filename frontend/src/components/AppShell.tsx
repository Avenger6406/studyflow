import { useQueryClient } from '@tanstack/react-query';
import { CalendarRange, History, LogOut, Settings, Sun } from 'lucide-react';
import { NavLink, Outlet, useNavigate } from 'react-router';
import { post } from '../api/client';
import type { User } from '../api/types';
import { Logo } from './ui';

const LINKS = [
  { to: '/today', label: 'Today', icon: Sun },
  { to: '/semester', label: 'Semester', icon: CalendarRange },
  { to: '/history', label: 'History', icon: History },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export function AppShell({ user }: { user: User }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const signOut = async () => {
    await post('/auth/logout').catch(() => undefined);
    client.clear();
    navigate('/', { replace: true });
  };
  return (
    <div className="shell">
      <aside className="rail" aria-label="Main">
        <NavLink to="/today" className="brand">
          <Logo />
          StudyFlow
        </NavLink>
        <nav className="nav">
          {LINKS.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to}>
              <Icon size={18} aria-hidden="true" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="rail-foot">
          {user.is_demo && (
            <p className="demo-flag">
              You’re in the demo. It resets after a day. <NavLink to="/signup">Create an account</NavLink> to keep a
              plan.
            </p>
          )}
          <p className="small muted" title={user.email}>
            {user.display_name}
          </p>
          <button className="btn ghost small" onClick={signOut} style={{ justifyContent: 'flex-start' }}>
            <LogOut size={16} aria-hidden="true" />
            Sign out
          </button>
        </div>
      </aside>
      <header className="topbar">
        <NavLink to="/today" className="brand">
          <Logo size={26} />
          StudyFlow
        </NavLink>
        <button className="icon-btn" onClick={signOut} aria-label="Sign out">
          <LogOut size={18} />
        </button>
      </header>
      <main className="main" id="main">
        <Outlet />
      </main>
      <nav className="tabbar" aria-label="Main">
        {LINKS.map(({ to, label, icon: Icon }) => (
          <NavLink key={to} to={to}>
            <Icon size={20} aria-hidden="true" />
            {label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
