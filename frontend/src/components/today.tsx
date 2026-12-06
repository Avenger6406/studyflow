import { AlertTriangle, Check, ChevronDown, Clock, MoreHorizontal, Play, SkipForward } from 'lucide-react';
import { useEffect, useState } from 'react';
import { actions, usePlanMutation } from '../api/hooks';
import type { PlanItem, StudyEvent, StudySession, Today } from '../api/types';
import { clock, daysLeft, kindLabel, minutes, shortDay } from '../lib/format';
import { CourseChip, Dialog, useToast } from './ui';

/* ------------------------------------------------------------------ semester load */

export function LoadMeter({ today }: { today: Today }) {
  const load = today.load;
  const status = load > 1 ? 'at_risk' : load > 0.85 ? 'tight' : 'on_track';
  const width = Math.min(100, (load / 1.25) * 100);
  const words =
    status === 'at_risk'
      ? 'More than your study time. Something has to give.'
      : status === 'tight'
        ? 'Tight. A missed day will be hard to absorb.'
        : 'On track, with room for a missed day.';
  return (
    <div className="meter">
      <div className="panel-head" style={{ marginBottom: 0 }}>
        <h2>Semester load</h2>
        <span className={`badge ${status}`}>{Math.round(load * 100)}%</span>
      </div>
      <p className="small muted">
        Your plan needs {Math.round(load * 100)}% of the study time you have. {words}
      </p>
      <div className={`meter-bar ${status}`} role="meter" aria-valuemin={0} aria-valuemax={125} aria-valuenow={Math.round(load * 100)} aria-label="Semester load">
        <span style={{ width: `${width}%` }} />
      </div>
      <div className="meter-scale">
        <span>0%</span>
        <span>100%: all your time</span>
      </div>
    </div>
  );
}

export function OverloadNotice({ today }: { today: Today }) {
  const o = today.overload;
  if (!o) return null;
  return (
    <div className="callout" role="alert">
      <AlertTriangle size={20} aria-hidden="true" />
      <div>
        <p style={{ fontWeight: 600 }}>This semester doesn’t fit your time yet.</p>
        <p className="small">
          Staying on track needs about {minutes(o.needed_per_day)} a day; you have {minutes(o.available_per_day)}.
          {o.course_code && o.target ? ` ${o.course_code} is the tightest, before ${o.target.title} on ${shortDay(o.target.due)}.` : ''}{' '}
          Add study time on the Semester page, or skip chapters that aren’t in the exam.
        </p>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ reminders */

export function Reminders({ events, title = 'Deadlines' }: { events: StudyEvent[]; title?: string }) {
  const finish = usePlanMutation((id: string) => actions.updateEvent(id, { done: true }));
  const toast = useToast();
  if (!events.length) return null;
  return (
    <section className="panel" aria-labelledby="reminders">
      <div className="panel-head">
        <h2 id="reminders">{title}</h2>
      </div>
      <ul className="rows">
        {events.map((e) => (
          <li key={e.id}>
            <div>
              <p className="primary">{e.title}</p>
              <p className="secondary">
                {kindLabel[e.kind]}, {shortDay(e.due_date)}
              </p>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <span className={`badge ${e.urgency}`}>{daysLeft(e.days_left)}</span>
              {!e.is_milestone && (
                <button
                  className="icon-btn"
                  aria-label={`Mark ${e.title} as done`}
                  title="Mark as done"
                  onClick={() => finish.mutate(e.id, { onSuccess: () => toast(`Marked “${e.title}” as done`) })}
                >
                  <Check size={18} />
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

/* ------------------------------------------------------------------ plan list */

export function PlanList({
  items,
  busy,
  onStart,
}: {
  items: PlanItem[];
  busy: boolean;
  onStart: (item: PlanItem) => void;
}) {
  return (
    <ul className="plan">
      {items.map((item) => (
        <PlanRow key={`${item.chapter_id}-${item.kind}`} item={item} busy={busy} onStart={onStart} />
      ))}
    </ul>
  );
}

function PlanRow({ item, busy, onStart }: { item: PlanItem; busy: boolean; onStart: (item: PlanItem) => void }) {
  const [menu, setMenu] = useState(false);
  const toast = useToast();
  const postpone = usePlanMutation(() => actions.postpone(item.chapter_id, 1));
  const skip = usePlanMutation(() => actions.chapterAction(item.chapter_id, 'skip'));
  return (
    <li className="plan-item">
      <div>
        <div className="meta">
          <CourseChip code={item.course_code} color={item.course_color} />
          <span className="small faint num">
            Chapter {item.chapter_order}
            {item.chapter_progress > 0 ? `, ${Math.round(item.chapter_progress * 100)}% done` : ''}
            {item.finishes_chapter ? ', finishes it' : ''}
          </span>
          {item.delay_count > 1 && <span className="badge notice">postponed {item.delay_count}×</span>}
        </div>
        <p className="title">{item.chapter_title}</p>
      </div>
      <div className="actions">
        <span className="num small muted" style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
          <Clock size={14} aria-hidden="true" />
          {minutes(item.minutes)}
        </span>
        <button className="btn small" disabled={busy} onClick={() => onStart(item)}>
          <Play size={14} aria-hidden="true" />
          Start
        </button>
        <div style={{ position: 'relative' }}>
          <button className="icon-btn" aria-label={`More for ${item.chapter_title}`} aria-expanded={menu} onClick={() => setMenu((v) => !v)}>
            <MoreHorizontal size={18} />
          </button>
          {menu && (
            <div
              className="panel"
              style={{ position: 'absolute', right: 0, top: 38, zIndex: 5, padding: 6, minWidth: 210, display: 'grid' }}
              onMouseLeave={() => setMenu(false)}
            >
              <button
                className="btn ghost small"
                style={{ justifyContent: 'flex-start' }}
                onClick={() => {
                  setMenu(false);
                  postpone.mutate(undefined, { onSuccess: () => toast(`${item.course_code} moved to tomorrow`) });
                }}
              >
                <SkipForward size={15} aria-hidden="true" /> Not today
              </button>
              <button
                className="btn ghost small"
                style={{ justifyContent: 'flex-start' }}
                onClick={() => {
                  setMenu(false);
                  skip.mutate(undefined, { onSuccess: () => toast('Chapter skipped. Restore it from the Semester page.') });
                }}
              >
                Skip this chapter
              </button>
            </div>
          )}
        </div>
      </div>
      <p className="why">{item.reason}</p>
    </li>
  );
}

export function AheadGroup({ items, busy, onStart }: { items: PlanItem[]; busy: boolean; onStart: (item: PlanItem) => void }) {
  const [open, setOpen] = useState(false);
  if (!items.length) return null;
  const total = items.reduce((sum, i) => sum + i.minutes, 0);
  return (
    <div>
      <div className="plan-group-head">
        <h2>Optional: get ahead</h2>
        <button className="btn ghost small" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {minutes(total)} of spare time
          <ChevronDown size={16} style={{ transform: open ? 'rotate(180deg)' : undefined }} aria-hidden="true" />
        </button>
      </div>
      {open && (
        <>
          <p className="small muted">Work done now is work you won’t have to do in exam week.</p>
          <PlanList items={items} busy={busy} onStart={onStart} />
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ running session */

export function SessionPanel({ session, item, title }: { session: StudySession; item?: PlanItem; title: string }) {
  const [elapsed, setElapsed] = useState(() => (Date.now() - new Date(session.started_at).getTime()) / 1000);
  const [ending, setEnding] = useState(false);
  const [actual, setActual] = useState<string>('');
  const toast = useToast();
  useEffect(() => {
    const timer = window.setInterval(() => setElapsed((Date.now() - new Date(session.started_at).getTime()) / 1000), 1000);
    return () => window.clearInterval(timer);
  }, [session.started_at]);

  const finish = usePlanMutation((args: { outcome: 'finish_chapter' | 'finish_part' | 'stop'; actual?: number }) =>
    actions.finishSession(session.id, args.outcome, args.actual),
  );
  const cancel = usePlanMutation(() => actions.cancelSession(session.id));
  const long = elapsed > 3 * 3600;
  const done = (outcome: 'finish_chapter' | 'finish_part' | 'stop') => {
    const value = Number(actual);
    finish.mutate(
      { outcome, actual: long && value > 0 ? value : undefined },
      {
        onSuccess: () => {
          setEnding(false);
          toast(outcome === 'finish_chapter' ? 'Chapter finished. Nice work.' : 'Session saved.');
        },
        onError: (e) => toast((e as Error).message, 'error'),
      },
    );
  };
  return (
    <section className="session" aria-live="polite" aria-label="Study session in progress">
      <div className="panel-head" style={{ marginBottom: 0 }}>
        <div>
          <p className="small muted">Studying now</p>
          <h2>{title}</h2>
        </div>
        <span className="timer" aria-label={`${Math.floor(elapsed / 60)} minutes so far`}>
          {clock(elapsed)}
        </span>
      </div>
      {item && <p className="small muted">Planned: {minutes(session.planned_minutes)}.</p>}
      <div className="choices">
        <button className="btn" onClick={() => setEnding(true)}>
          End session
        </button>
        <button className="btn ghost" onClick={() => cancel.mutate()}>
          Cancel, nothing studied
        </button>
      </div>
      <Dialog open={ending} onClose={() => setEnding(false)} title="How far did you get?">
        <p className="muted">This tells StudyFlow how long chapters take you, so tomorrow’s plan fits better.</p>
        {long && (
          <div className="field">
            <label htmlFor="actual">The timer ran for {Math.round(elapsed / 60)} minutes. How long did you actually study?</label>
            <input id="actual" className="input" inputMode="numeric" placeholder="Minutes" value={actual} onChange={(e) => setActual(e.target.value)} />
          </div>
        )}
        <div className="dialog-actions" style={{ justifyContent: 'stretch', display: 'grid' }}>
          <button className="btn" disabled={finish.isPending} onClick={() => done('finish_chapter')}>
            I finished the chapter
          </button>
          <button className="btn secondary" disabled={finish.isPending} onClick={() => done('finish_part')}>
            I finished today’s part
          </button>
          <button className="btn ghost" disabled={finish.isPending} onClick={() => done('stop')}>
            I stopped early
          </button>
        </div>
      </Dialog>
    </section>
  );
}
