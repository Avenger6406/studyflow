import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router';
import { post } from '../api/client';
import { keys, useMe } from '../api/hooks';
import type { User } from '../api/types';
import { Logo } from '../components/ui';

/** Only same-site paths: "next" comes from the URL, so it must not send people elsewhere. */
export function safeNext(value: string | null): string {
  if (!value || !value.startsWith('/') || value.startsWith('//') || value.startsWith('/\\')) return '/today';
  return value;
}

export function AuthPage({ mode }: { mode: 'signin' | 'signup' }) {
  const me = useMe();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get('next'));
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const signup = mode === 'signup';

  // A demo visitor can still sign in or create a real account.
  if (me.data && !me.data.is_demo) return <Navigate to={next} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const user = signup
        ? await post<User>('/auth/register', { email, password, display_name: name.trim() })
        : await post<User>('/auth/login', { email, password });
      client.clear();
      client.setQueryData(keys.me, user);
      navigate(signup ? '/setup' : next, { replace: true });
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <main className="auth" id="main">
      <div className="panel">
        <Link to="/" className="brand" style={{ padding: 0 }}>
          <Logo />
          StudyFlow
        </Link>
        <h1>{signup ? 'Create your account' : 'Welcome back'}</h1>
        <p className="muted" style={{ marginBottom: 20 }}>
          {signup ? 'Your plan, your pace data and nothing else. Delete it any time.' : 'Sign in to see today’s plan.'}
        </p>
        <form className="form" onSubmit={submit}>
          {signup && (
            <div className="field">
              <label htmlFor="name">Your name</label>
              <input id="name" className="input" autoComplete="name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
            </div>
          )}
          <div className="field">
            <label htmlFor="email">Email</label>
            <input id="email" className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              className="input"
              type="password"
              autoComplete={signup ? 'new-password' : 'current-password'}
              required
              minLength={signup ? 10 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-describedby={signup ? 'password-hint' : undefined}
            />
            {signup && (
              <p className="hint" id="password-hint">
                At least 10 characters. A short sentence is easy to remember and hard to guess.
              </p>
            )}
          </div>
          {error && (
            <p className="error-text" role="alert">
              {error}
            </p>
          )}
          <button className="btn large" disabled={busy}>
            {busy ? (signup ? 'Creating your account…' : 'Signing in…') : signup ? 'Create account' : 'Sign in'}
          </button>
        </form>
        <p className="small muted" style={{ marginTop: 18 }}>
          {signup ? (
            <>
              Already have an account? <Link to={`/signin${params.toString() ? `?${params}` : ''}`}>Sign in</Link>
            </>
          ) : (
            <>
              New here? <Link to="/signup">Create an account</Link> or <Link to="/">try the demo</Link>.
            </>
          )}
        </p>
      </div>
    </main>
  );
}
