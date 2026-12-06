import { X } from 'lucide-react';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { courseColor } from '../lib/colors';

/* ------------------------------------------------------------------ logo */

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="var(--ink)" />
      <path d="M7 21.5c4.5 0 4.5-11 9-11s4.5 11 9 11" fill="none" stroke="var(--highlight)" strokeWidth="3" strokeLinecap="round" />
      <circle cx="25" cy="21.5" r="2.2" fill="var(--highlight)" />
    </svg>
  );
}

/* ------------------------------------------------------------------ toasts */

interface Toast {
  id: number;
  text: string;
  tone: 'info' | 'error';
}

const ToastContext = createContext<(text: string, tone?: Toast['tone']) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const counter = useRef(0);
  const push = useCallback((text: string, tone: Toast['tone'] = 'info') => {
    const id = ++counter.current;
    setToasts((all) => [...all, { id, text, tone }]);
    window.setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), tone === 'error' ? 6000 : 3500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.tone === 'error' ? 'error' : ''}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);

/* ------------------------------------------------------------------ dialog */

export function Dialog({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal?.();
    if (!open && dialog.open) dialog.close?.();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} onCancel={onClose} aria-label={title}>
      {open && (
        <div className="dialog-body">
          <div className="panel-head" style={{ marginBottom: 0 }}>
            <h2>{title}</h2>
            <button className="icon-btn" onClick={onClose} aria-label="Close">
              <X size={18} />
            </button>
          </div>
          {children}
        </div>
      )}
    </dialog>
  );
}

/* ------------------------------------------------------------------ small pieces */

export function CourseChip({ code, color }: { code: string; color: string }) {
  return (
    <span className="chip" style={{ ['--chip' as string]: courseColor(color) }}>
      {code}
    </span>
  );
}

export function Skeleton({ height = 18, width = '100%' }: { height?: number; width?: number | string }) {
  return <div className="skeleton" style={{ height, width }} aria-hidden="true" />;
}

export function PageSkeleton() {
  return (
    <div className="page" aria-busy="true">
      <Skeleton height={40} width={280} />
      <div style={{ height: 24 }} />
      <div className="stack">
        <Skeleton height={140} />
        <Skeleton height={64} />
        <Skeleton height={64} />
      </div>
    </div>
  );
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="page">
      <div className="empty">
        <h2>That didn’t load</h2>
        <p>{message}</p>
        {retry && (
          <button className="btn secondary" onClick={retry}>
            Try again
          </button>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ theme */

type Theme = 'light' | 'dark' | 'system';

function readTheme(): Theme {
  try {
    const value = localStorage.getItem('studyflow-theme');
    return value === 'light' || value === 'dark' ? value : 'system';
  } catch {
    return 'system';
  }
}

function applyTheme(theme: Theme) {
  const dark = theme === 'dark' || (theme === 'system' && window.matchMedia?.('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(readTheme);
  useEffect(() => {
    applyTheme(theme);
    if (theme !== 'system') return;
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const onChange = () => applyTheme('system');
    media?.addEventListener('change', onChange);
    return () => media?.removeEventListener('change', onChange);
  }, [theme]);
  const update = useCallback((next: Theme) => {
    try {
      if (next === 'system') localStorage.removeItem('studyflow-theme');
      else localStorage.setItem('studyflow-theme', next);
    } catch {
      /* private mode: the choice lasts for this visit */
    }
    setTheme(next);
  }, []);
  return useMemo(() => [theme, update], [theme, update]);
}

export function initTheme() {
  applyTheme(readTheme());
}
