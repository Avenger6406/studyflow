import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';
import { del, patch, post, put } from '../api/client';
import { keys, useAIStatus, useMe } from '../api/hooks';
import type { AIStatus } from '../api/types';
import { Dialog, ErrorState, PageSkeleton, useTheme, useToast } from '../components/ui';

export function SettingsPage() {
  const me = useMe();
  const [theme, setTheme] = useTheme();
  if (me.isPending) return <PageSkeleton />;
  if (me.isError || !me.data) return <ErrorState message="Your account could not be loaded." />;
  const user = me.data;
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          <p>{user.email.endsWith('.invalid') ? 'Demo account' : user.email}</p>
        </div>
      </header>
      <div className="stack">
        <ProfilePanel name={user.display_name} />
        <section className="panel" aria-labelledby="look-head">
          <div className="panel-head">
            <h2 id="look-head">Appearance</h2>
          </div>
          <div className="segmented" role="group" aria-label="Theme">
            {(['system', 'light', 'dark'] as const).map((t) => (
              <button key={t} aria-pressed={theme === t} onClick={() => setTheme(t)}>
                {t === 'system' ? 'Match device' : t === 'light' ? 'Light' : 'Dark'}
              </button>
            ))}
          </div>
        </section>
        <AIKeyPanel demo={user.is_demo} />
        {!user.is_demo && <PasswordPanel />}
        <DangerPanel demo={user.is_demo} />
      </div>
    </div>
  );
}

function ProfilePanel({ name }: { name: string }) {
  const [value, setValue] = useState(name);
  const client = useQueryClient();
  const toast = useToast();
  return (
    <form
      className="panel form"
      onSubmit={async (e) => {
        e.preventDefault();
        await patch('/auth/me', { display_name: value });
        await client.invalidateQueries({ queryKey: keys.me });
        toast('Name saved');
      }}
    >
      <div className="field">
        <label htmlFor="name">Your name</label>
        <input id="name" className="input" maxLength={80} value={value} onChange={(e) => setValue(e.target.value)} />
      </div>
      <div>
        <button className="btn secondary small" disabled={!value.trim() || value === name}>
          Save name
        </button>
      </div>
    </form>
  );
}

function AIKeyPanel({ demo }: { demo: boolean }) {
  const status = useAIStatus();
  const client = useQueryClient();
  const toast = useToast();
  const [provider, setProvider] = useState<'gemini' | 'openai'>('gemini');
  const [key, setKey] = useState('');
  const [error, setError] = useState('');
  const s: AIStatus | undefined = status.data;
  const saveKey = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    try {
      await put('/settings/ai', { provider, api_key: key.trim() });
      setKey('');
      await client.invalidateQueries({ queryKey: keys.ai });
      toast('Key saved. Imports now use your key.');
    } catch (err) {
      setError((err as Error).message);
    }
  };
  const removeKey = async () => {
    await del('/settings/ai');
    await client.invalidateQueries({ queryKey: keys.ai });
    toast('Key removed');
  };
  return (
    <section className="panel" aria-labelledby="ai-head">
      <div className="panel-head">
        <h2 id="ai-head">AI import</h2>
        {s && s.operator_provider !== 'disabled' && s.operator_provider !== 'replay' && (
          <p className="num">
            {s.imports_this_month} of {s.monthly_quota} free imports used this month
          </p>
        )}
      </div>
      <p className="small muted" style={{ marginBottom: 14 }}>
        AI only reads syllabus and exam-schedule screenshots; daily planning never calls it. Most courses are already
        in the shared catalog, so you may never need a key. With your own key, imports are unlimited and bill your free
        Gemini quota. The key is encrypted at rest and never shown again.
      </p>
      {s?.own_key ? (
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <p>
            Using your {s.own_provider === 'openai' ? 'OpenAI' : 'Gemini'} key ending in <span className="num">{s.own_key_hint}</span>.
          </p>
          <button className="btn secondary small" onClick={removeKey}>
            Remove key
          </button>
        </div>
      ) : demo ? (
        <p className="small muted">Create an account to add your own key.</p>
      ) : (
        <form className="form" onSubmit={saveKey}>
          <div className="row-fields">
            <div className="field">
              <label htmlFor="provider">Provider</label>
              <select id="provider" className="select" value={provider} onChange={(e) => setProvider(e.target.value as 'gemini' | 'openai')}>
                <option value="gemini">Google Gemini</option>
                <option value="openai">OpenAI</option>
              </select>
            </div>
            <div className="field" style={{ gridColumn: 'span 2' }}>
              <label htmlFor="api-key">API key</label>
              <input id="api-key" className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
            </div>
          </div>
          <p className="hint">
            Get a free Gemini key in Google AI Studio. Never paste a key anywhere you don’t trust.
          </p>
          {error && (
            <p className="error-text" role="alert">
              {error}
            </p>
          )}
          <div>
            <button className="btn small" disabled={key.trim().length < 10}>
              Save key
            </button>
          </div>
        </form>
      )}
    </section>
  );
}

function PasswordPanel() {
  const toast = useToast();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [error, setError] = useState('');
  return (
    <form
      className="panel form"
      onSubmit={async (e) => {
        e.preventDefault();
        setError('');
        try {
          await post('/auth/password', { current_password: current, new_password: next });
          setCurrent('');
          setNext('');
          toast('Password changed. Other devices were signed out.');
        } catch (err) {
          setError((err as Error).message);
        }
      }}
    >
      <h2>Password</h2>
      <div className="row-fields">
        <div className="field">
          <label htmlFor="pw-current">Current password</label>
          <input id="pw-current" type="password" autoComplete="current-password" className="input" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="pw-new">New password</label>
          <input id="pw-new" type="password" autoComplete="new-password" className="input" value={next} onChange={(e) => setNext(e.target.value)} />
        </div>
      </div>
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
      <div>
        <button className="btn secondary small" disabled={!current || next.length < 10}>
          Change password
        </button>
      </div>
    </form>
  );
}

function DangerPanel({ demo }: { demo: boolean }) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const client = useQueryClient();
  return (
    <section className="panel" aria-labelledby="delete-head">
      <h2 id="delete-head">Delete account</h2>
      <p className="small muted" style={{ margin: '6px 0 12px' }}>
        Removes your semester, courses, study history and key from StudyFlow. Course structures you shared stay in the
        catalog without your name.
      </p>
      <button className="btn secondary small" onClick={() => setOpen(true)}>
        {demo ? 'End demo' : 'Delete my account'}
      </button>
      <Dialog open={open} onClose={() => setOpen(false)} title={demo ? 'End the demo?' : 'Delete your account?'}>
        <p className="muted">This can’t be undone.</p>
        <div className="dialog-actions">
          <button className="btn ghost" onClick={() => setOpen(false)}>
            Keep it
          </button>
          <button
            className="btn danger"
            onClick={async () => {
              await del('/auth/me');
              client.clear();
              navigate('/', { replace: true });
            }}
          >
            {demo ? 'End demo' : 'Delete account'}
          </button>
        </div>
      </Dialog>
    </section>
  );
}
