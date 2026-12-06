import { Check } from 'lucide-react';
import { Link } from 'react-router';
import { actions, useCourses, useEvents, useMe, usePlanMutation, useToday } from '../api/hooks';
import type { PlanItem } from '../api/types';
import { AheadGroup, LoadMeter, OverloadNotice, PlanList, Reminders, SessionPanel } from '../components/today';
import { CourseChip, ErrorState, PageSkeleton, useToast } from '../components/ui';
import { firstName, greeting, kindLabel, longDay, minutes, paceStatusLabel, shortDay } from '../lib/format';

export function TodayPage() {
  const today = useToday();
  const courses = useCourses();
  const events = useEvents();
  const me = useMe();
  const toast = useToast();
  const start = usePlanMutation((item: PlanItem) => actions.startSession(item.chapter_id, item.minutes));

  if (today.isPending) return <PageSkeleton />;
  if (today.isError) return <ErrorState message={today.error.message} retry={() => today.refetch()} />;
  const t = today.data;
  const required = t.items.filter((i) => i.kind === 'required');
  const ahead = t.items.filter((i) => i.kind === 'ahead');
  const requiredMinutes = required.reduce((s, i) => s + i.minutes, 0);
  const chapterTitle = new Map(
    (courses.data ?? []).flatMap((c) => c.chapters.map((ch) => [ch.id, `${c.code}: ${ch.title}`] as const)),
  );
  const active = t.active_session;
  const busy = Boolean(active) || start.isPending;
  const onStart = (item: PlanItem) =>
    start.mutate(item, { onError: (e) => toast((e as Error).message, 'error') });
  const name = me.data ? firstName(me.data.display_name) : '';
  const doneTotal = t.studied_minutes;
  const progress = requiredMinutes + doneTotal > 0 ? doneTotal / (requiredMinutes + doneTotal) : 0;

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="muted">{longDay(t.day)}, week {t.week_of_semester} of {t.weeks_in_semester}</p>
          <h1>
            {greeting()}
            {name ? `, ${name}` : ''}
          </h1>
        </div>
      </header>

      <div className="grid-today">
        <div className="stack">
          {active && (
            <SessionPanel
              session={active}
              item={t.items.find((i) => i.chapter_id === active.chapter_id)}
              title={chapterTitle.get(active.chapter_id) ?? 'Your session'}
            />
          )}

          <section className="panel focus" aria-labelledby="today-plan">
            <h2 id="today-plan" className="sr-only">
              Today’s plan
            </h2>
            {t.capacity === 0 ? (
              <p className="focus-line">No study time planned today. Rest is part of the plan.</p>
            ) : requiredMinutes === 0 && t.items.length === 0 && doneTotal === 0 ? (
              <p className="focus-line">Nothing left to study. Every chapter is done.</p>
            ) : requiredMinutes === 0 ? (
              <p className="focus-line">You’re on track for today{doneTotal ? ` after ${minutes(doneTotal)} of study` : ''}.</p>
            ) : (
              <p className="focus-line">
                <span className="highlighter num">{minutes(requiredMinutes)}</span> keeps every course on track today.
              </p>
            )}
            {t.capacity > 0 && (
              <div>
                <div className="progress" aria-label={`${Math.round(progress * 100)}% of today’s plan done`}>
                  <span style={{ width: `${progress * 100}%` }} />
                </div>
                <p className="small muted" style={{ marginTop: 8 }}>
                  {minutes(doneTotal)} studied of {minutes(t.capacity)} you set aside for{' '}
                  {new Intl.DateTimeFormat('en-GB', { weekday: 'long' }).format(new Date(`${t.day}T12:00:00`))}s.
                </p>
              </div>
            )}
            {required.length > 0 && <PlanList items={required} busy={busy} onStart={onStart} />}
            <AheadGroup items={ahead} busy={busy} onStart={onStart} />
            {t.completed_today.length > 0 && (
              <div>
                <div className="plan-group-head">
                  <h2>Done today</h2>
                </div>
                <ul className="plan">
                  {t.completed_today.map((s) => (
                    <li key={s.id} className="plan-item done">
                      <p className="title">{chapterTitle.get(s.chapter_id) ?? 'Chapter'}</p>
                      <span className="small muted num" style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                        <Check size={15} aria-hidden="true" />
                        {minutes(s.actual_minutes ?? 0)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        </div>

        <aside className="stack" aria-label="Semester status">
          <OverloadNotice today={t} />
          <section className="panel">
            <LoadMeter today={t} />
          </section>
          <Reminders events={t.reminders} />
          {events.data && !events.data.some((e) => e.is_milestone) && (
            <section className="panel" aria-labelledby="no-exams">
              <h2 id="no-exams">No exam dates yet</h2>
              <p className="small muted" style={{ margin: '6px 0 14px' }}>
                Until you add them, each course is paced to finish by the end of the semester. Test and exam dates make
                the plan sharper.
              </p>
              <Link className="btn secondary small" to="/import?step=exams">
                Add exam dates
              </Link>
            </section>
          )}
          {t.upcoming.some((e) => e.is_milestone) && (
            <section className="panel" aria-labelledby="exams">
              <div className="panel-head">
                <h2 id="exams">Tests and exams</h2>
                <Link to="/semester" className="small">
                  Semester plan
                </Link>
              </div>
              <ul className="rows">
                {t.upcoming
                  .filter((e) => e.is_milestone)
                  .slice(0, 5)
                  .map((e) => {
                    const course = courses.data?.find((c) => c.id === e.course_id);
                    const pace = t.paces.find((p) => p.course_id === e.course_id);
                    return (
                      <li key={e.id}>
                        <div>
                          <p className="primary">
                            {course ? <CourseChip code={course.code} color={course.color} /> : null} {kindLabel[e.kind]}
                          </p>
                          <p className="secondary">{shortDay(e.due_date)}</p>
                        </div>
                        {pace && <span className={`badge ${pace.status}`}>{paceStatusLabel[pace.status] ?? pace.status}</span>}
                      </li>
                    );
                  })}
              </ul>
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
