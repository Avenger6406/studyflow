import { Check, Plus, Trash2 } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router';
import { actions, useCourses, useEvents, useForecast, usePlanMutation, useSemester, useStudied, useToday } from '../api/hooks';
import type { Course, EventKind, Semester, StudyEvent } from '../api/types';
import { PaceStrip } from '../components/PaceStrip';
import { CourseChip, Dialog, ErrorState, PageSkeleton, useToast } from '../components/ui';
import { courseColor } from '../lib/colors';
import { daysLeft, hours, kindLabel, minutes, paceSentence, ranges, shortDay } from '../lib/format';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export function SemesterPage() {
  const semester = useSemester();
  const courses = useCourses();
  const events = useEvents();
  const forecast = useForecast();
  const today = useToday();
  const studied = useStudied();

  if (semester.isPending || courses.isPending || events.isPending) return <PageSkeleton />;
  if (semester.isError || courses.isError || events.isError || !semester.data)
    return <ErrorState message="Your semester could not be loaded." retry={() => semester.refetch()} />;
  const s = semester.data;
  const days = forecast.data ?? [];
  const busiest = days.reduce<(typeof days)[number] | undefined>((best, d) => (!best || d.required > best.required ? d : best), undefined);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>{s.name}</h1>
          <p>
            {shortDay(s.start_date)} to {shortDay(s.end_date)}
            {today.data ? `, week ${today.data.week_of_semester} of ${today.data.weeks_in_semester}` : ''}
          </p>
        </div>
        <Link to="/import" className="btn secondary">
          <Plus size={16} aria-hidden="true" />
          Add courses or exam dates
        </Link>
      </header>

      <section className="panel" aria-labelledby="strip-head">
        <div className="panel-head">
          <h2 id="strip-head">Where your study time goes</h2>
          <p>
            {busiest && busiest.required > 0
              ? `Busiest day ahead: ${shortDay(busiest.day)}, ${minutes(busiest.required)} of your ${minutes(busiest.capacity)}`
              : 'Add a course to see the plan.'}
          </p>
        </div>
        <PaceStrip
          start={s.start_date}
          end={s.end_date}
          today={s.today}
          courses={courses.data}
          events={events.data}
          days={days}
          studied={studied.data ?? []}
          label={`${s.name} pace strip`}
        />
        <div className="legend">
          <span>Grey bars: what you studied</span>
          <span>Coloured bars: what the plan asks for</span>
          <span>Ring: test or exam</span>
          <span>Ring with a dot: final exam</span>
          <span>Diamond: project, report or presentation</span>
        </div>
      </section>

      <div className="split" style={{ marginTop: 16 }}>
        <EventsPanel events={events.data} courses={courses.data} today={s.today} />
        <CapacityPanel semester={s} />
      </div>

      <section className="panel" style={{ marginTop: 16 }} aria-labelledby="courses-head">
        <div className="panel-head">
          <h2 id="courses-head">Courses and chapters</h2>
          <p>Chapters stay in syllabus order. Skip the ones that aren’t in your exams.</p>
        </div>
        {courses.data.map((c) => (
          <CourseBlock key={c.id} course={c} />
        ))}
        {courses.data.length === 0 && (
          <div className="empty">
            <h2>No courses yet</h2>
            <p>Add your courses from the catalog or a syllabus screenshot.</p>
            <Link className="btn" to="/import">
              Add courses
            </Link>
          </div>
        )}
      </section>
    </div>
  );
}

function CourseBlock({ course }: { course: Course }) {
  const toast = useToast();
  const act = usePlanMutation((args: { id: string; action: 'skip' | 'restore' | 'reopen' | 'complete' }) =>
    actions.chapterAction(args.id, args.action),
  );
  const remove = usePlanMutation(() => actions.deleteCourse(course.id));
  const [confirm, setConfirm] = useState(false);
  const [showDone, setShowDone] = useState(false);
  const done = course.chapters.filter((ch) => ch.status === 'completed');
  const fold = done.length > 2 && !showDone;
  const visible = fold ? course.chapters.filter((ch) => ch.status !== 'completed') : course.chapters;
  const confident = course.pace_samples >= 3;
  return (
    <div className="course-block" style={{ ['--chip' as string]: courseColor(course.color) }}>
      <div className="course-head">
        <div>
          <p style={{ display: 'flex', gap: 10, alignItems: 'baseline', flexWrap: 'wrap' }}>
            <CourseChip code={course.code} color={course.color} />
            <span style={{ fontWeight: 600 }}>{course.name}</span>
          </p>
          <p className="small muted" style={{ marginTop: 4 }}>
            {Math.round(course.progress * 100)}% done, about {hours(course.remaining_minutes)} left at your pace.{' '}
            {confident
              ? `${paceSentence(course.pace_factor)} (likely ${course.pace_low.toFixed(1)}× to ${course.pace_high.toFixed(1)}×, from ${course.pace_samples} sessions).`
              : 'Your pace here is learned from your first sessions.'}
          </p>
        </div>
        <button className="icon-btn" aria-label={`Remove ${course.code}`} onClick={() => setConfirm(true)}>
          <Trash2 size={17} />
        </button>
      </div>
      <ul className="chapters">
        {fold && (
          <li className="completed folded">
            <span className="order">
              <Check size={15} aria-label="Finished" />
            </span>
            <span className="name">
              {done.length === 1 ? 'Chapter' : 'Chapters'} {ranges(done.map((ch) => ch.order))} finished
            </span>
            <span />
            <span>
              <button className="btn ghost small" onClick={() => setShowDone(true)}>
                Show
              </button>
            </span>
          </li>
        )}
        {visible.map((ch) => (
          <li key={ch.id} className={ch.status}>
            <span className="order">{ch.status === 'completed' ? <Check size={15} aria-label="Finished" /> : ch.order}</span>
            <span className="name">{ch.title}</span>
            <span className="mini-progress" aria-hidden="true">
              {ch.status === 'in_progress' && <span style={{ width: `${ch.progress * 100}%` }} />}
            </span>
            <span>
              {ch.status === 'completed' ? (
                <button className="btn ghost small" onClick={() => act.mutate({ id: ch.id, action: 'reopen' })}>
                  Reopen
                </button>
              ) : ch.status === 'skipped' ? (
                <button className="btn ghost small" onClick={() => act.mutate({ id: ch.id, action: 'restore' })}>
                  Restore
                </button>
              ) : (
                <span style={{ display: 'inline-flex' }}>
                  <button
                    className="btn ghost small"
                    title="Mark as already studied"
                    onClick={() => act.mutate({ id: ch.id, action: 'complete' }, { onSuccess: () => toast(`Chapter ${ch.order} marked as studied`) })}
                  >
                    Done
                  </button>
                  <button
                    className="btn ghost small"
                    title="Not in your exams"
                    onClick={() => act.mutate({ id: ch.id, action: 'skip' }, { onSuccess: () => toast(`Chapter ${ch.order} skipped`) })}
                  >
                    Skip
                  </button>
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
      {course.undated_assessments.length > 0 && (
        <p className="small muted" style={{ marginTop: 8 }}>
          Waiting for a date: {course.undated_assessments.map((a) => a.title).join(', ')}.{' '}
          <Link to="/import?step=exams">Import your exam schedule</Link> or use Add a date.
        </p>
      )}
      <Dialog open={confirm} onClose={() => setConfirm(false)} title={`Remove ${course.code}?`}>
        <p className="muted">Its chapters, dates and study history go too. This can’t be undone.</p>
        <div className="dialog-actions">
          <button className="btn ghost" onClick={() => setConfirm(false)}>
            Keep it
          </button>
          <button className="btn danger" onClick={() => remove.mutate(undefined, { onSuccess: () => toast(`${course.code} removed`) })}>
            Remove course
          </button>
        </div>
      </Dialog>
    </div>
  );
}

function EventsPanel({ events, courses, today }: { events: StudyEvent[]; courses: Course[]; today: string }) {
  const [adding, setAdding] = useState(false);
  const upcoming = events.filter((e) => e.due_date >= today && !e.done);
  const byId = useMemo(() => new Map(courses.map((c) => [c.id, c])), [courses]);
  const remove = usePlanMutation((id: string) => actions.deleteEvent(id));
  return (
    <section className="panel" aria-labelledby="dates-head">
      <div className="panel-head">
        <h2 id="dates-head">Dates</h2>
        <button className="btn secondary small" onClick={() => setAdding(true)}>
          <Plus size={14} aria-hidden="true" />
          Add a date
        </button>
      </div>
      {upcoming.length === 0 ? (
        <p className="muted small">No upcoming dates. Import your exam schedule or add one.</p>
      ) : (
        <ul className="rows">
          {upcoming.map((e) => {
            const course = e.course_id ? byId.get(e.course_id) : undefined;
            return (
              <li key={e.id}>
                <div>
                  <p className="primary">
                    {course && <CourseChip code={course.code} color={course.color} />} {e.title}
                  </p>
                  <p className="secondary">
                    {kindLabel[e.kind]}, {shortDay(e.due_date)}
                    {e.covers_through_order ? `, chapters 1–${e.covers_through_order}` : ''}
                  </p>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  <span className={`badge ${e.urgency}`}>{daysLeft(e.days_left)}</span>
                  <button className="icon-btn" aria-label={`Delete ${e.title}`} onClick={() => remove.mutate(e.id)}>
                    <Trash2 size={16} />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <AddEventDialog open={adding} onClose={() => setAdding(false)} courses={courses} />
    </section>
  );
}

const KINDS: EventKind[] = ['progress_test', 'practical_exam', 'final_exam', 'quiz', 'assignment', 'project', 'presentation', 'report', 'other'];

function AddEventDialog({ open, onClose, courses }: { open: boolean; onClose: () => void; courses: Course[] }) {
  const toast = useToast();
  const [form, setForm] = useState({ course_id: courses[0]?.id ?? '', kind: 'progress_test' as EventKind, title: '', due_date: '', covers: '' });
  const add = usePlanMutation(() =>
    actions.addEvent({
      course_id: form.course_id || null,
      kind: form.kind,
      title: form.title || kindLabel[form.kind],
      due_date: form.due_date,
      covers_through_order: form.covers ? Number(form.covers) : null,
    }),
  );
  const course = courses.find((c) => c.id === form.course_id);
  return (
    <Dialog open={open} onClose={onClose} title="Add a date">
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate(undefined, {
            onSuccess: () => {
              toast('Date added. The plan has been updated.');
              onClose();
            },
            onError: (err) => toast((err as Error).message, 'error'),
          });
        }}
      >
        <div className="row-fields">
          <div className="field">
            <label htmlFor="ev-course">Course</label>
            <select id="ev-course" className="select" value={form.course_id} onChange={(e) => setForm({ ...form, course_id: e.target.value })}>
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code}
                </option>
              ))}
              <option value="">No course (personal deadline)</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="ev-kind">What</label>
            <select id="ev-kind" className="select" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as EventKind })}>
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {kindLabel[k]}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="field">
          <label htmlFor="ev-title">Name</label>
          <input id="ev-title" className="input" placeholder={kindLabel[form.kind]} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        </div>
        <div className="row-fields">
          <div className="field">
            <label htmlFor="ev-date">Date</label>
            <input id="ev-date" type="date" required className="input" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} />
          </div>
          {['quiz', 'progress_test', 'practical_exam'].includes(form.kind) && course && (
            <div className="field">
              <label htmlFor="ev-covers">Covers chapters 1 to</label>
              <input id="ev-covers" className="input" inputMode="numeric" placeholder={`1–${course.chapters.length}`} value={form.covers} onChange={(e) => setForm({ ...form, covers: e.target.value.replace(/\D/g, '') })} />
            </div>
          )}
        </div>
        <p className="hint">Tests and exams shape the daily plan. Projects, reports and presentations become reminders.</p>
        <div className="dialog-actions">
          <button type="button" className="btn ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="btn" disabled={add.isPending || !form.due_date}>
            Add date
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function CapacityPanel({ semester }: { semester: Semester }) {
  const toast = useToast();
  const [values, setValues] = useState(semester.weekday_minutes.map(String));
  const save = usePlanMutation(() =>
    actions.saveSemester({
      name: semester.name,
      start_date: semester.start_date,
      end_date: semester.end_date,
      timezone: semester.timezone,
      weekday_minutes: values.map((v) => Math.min(960, Math.max(0, Number(v) || 0))),
    }),
  );
  const weekly = values.reduce((sum, v) => sum + (Number(v) || 0), 0);
  const changed = values.some((v, i) => Number(v) !== semester.weekday_minutes[i]);
  return (
    <section className="panel" aria-labelledby="time-head">
      <div className="panel-head">
        <h2 id="time-head">Study time</h2>
        <p className="num">{minutes(weekly)} a week</p>
      </div>
      <p className="small muted" style={{ marginBottom: 12 }}>
        Minutes you can study outside class on each day. The plan never asks for more.
      </p>
      <div className="weekdays">
        {WEEKDAYS.map((d, i) => (
          <div className="field" key={d}>
            <label htmlFor={`wd-${d}`}>{d}</label>
            <input
              id={`wd-${d}`}
              className="input num"
              inputMode="numeric"
              value={values[i]}
              onChange={(e) => setValues(values.map((v, j) => (j === i ? e.target.value.replace(/\D/g, '').slice(0, 3) : v)))}
            />
          </div>
        ))}
      </div>
      <div style={{ marginTop: 14, display: 'flex', justifyContent: 'flex-end' }}>
        <button className="btn small" disabled={!changed || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => toast('Study time saved. The plan has been updated.') })}>
          Save study time
        </button>
      </div>
    </section>
  );
}
