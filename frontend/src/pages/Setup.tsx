import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { actions, useCourses, useInvalidatePlan, useSemester } from '../api/hooks';
import type { Semester } from '../api/types';
import { AIImport, CatalogPicker } from '../components/ImportFlow';
import { CourseChip, PageSkeleton, useToast } from '../components/ui';
import { minutes } from '../lib/format';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const STEPS = ['Your semester', 'Courses', 'Exam dates'] as const;

/** First-run setup: semester and study time, then courses, then exam dates. */
export function SetupPage() {
  const semester = useSemester();
  const [step, setStep] = useState<number | null>(null);
  if (semester.isPending) return <PageSkeleton />;
  const current = step ?? (semester.data ? 1 : 0);
  return (
    <div className="page" style={{ maxWidth: 880 }}>
      <header className="page-head">
        <div>
          <h1>Set up your semester</h1>
          <p>Three short steps. You can change everything later.</p>
        </div>
      </header>
      <ol className="steps" aria-label="Setup steps">
        {STEPS.map((label, i) => (
          <li key={label} aria-current={i === current ? 'step' : undefined} className={i < current ? 'done' : ''}>
            {label}
          </li>
        ))}
      </ol>
      {current === 0 && <SemesterForm semester={semester.data ?? null} onSaved={() => setStep(1)} />}
      {current === 1 && <CoursesStep onNext={() => setStep(2)} onBack={() => setStep(0)} />}
      {current === 2 && <ExamsStep onBack={() => setStep(1)} />}
    </div>
  );
}

function defaultSemester() {
  const now = new Date();
  const monday = new Date(now);
  monday.setDate(now.getDate() - ((now.getDay() + 6) % 7));
  const end = new Date(monday);
  end.setDate(monday.getDate() + 14 * 7 - 1);
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  return { start: iso(monday), end: iso(end) };
}

export function SemesterForm({ semester, onSaved }: { semester: Semester | null; onSaved: () => void }) {
  const fallback = defaultSemester();
  const [name, setName] = useState(semester?.name ?? 'Fall 2026');
  const [start, setStart] = useState(semester?.start_date ?? fallback.start);
  const [end, setEnd] = useState(semester?.end_date ?? fallback.end);
  const [days, setDays] = useState((semester?.weekday_minutes ?? [120, 120, 120, 120, 120, 180, 60]).map(String));
  const [error, setError] = useState('');
  const invalidate = useInvalidatePlan();
  const weekly = days.reduce((sum, d) => sum + (Number(d) || 0), 0);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    try {
      await actions.saveSemester({
        name,
        start_date: start,
        end_date: end,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Ho_Chi_Minh',
        weekday_minutes: days.map((d) => Math.min(960, Number(d) || 0)),
      });
      await invalidate();
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <form className="panel form" onSubmit={save}>
      <div className="row-fields">
        <div className="field">
          <label htmlFor="sem-name">Semester</label>
          <input id="sem-name" className="input" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="sem-start">First day</label>
          <input id="sem-start" type="date" required className="input" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="sem-end">Last exam day</label>
          <input id="sem-end" type="date" required className="input" value={end} onChange={(e) => setEnd(e.target.value)} />
        </div>
      </div>
      <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="label" style={{ marginBottom: 6 }}>
          Study time outside class, in minutes
        </legend>
        <div className="weekdays">
          {WEEKDAYS.map((d, i) => (
            <div className="field" key={d}>
              <label htmlFor={`setup-${d}`}>{d}</label>
              <input
                id={`setup-${d}`}
                className="input num"
                inputMode="numeric"
                value={days[i]}
                onChange={(e) => setDays(days.map((v, j) => (j === i ? e.target.value.replace(/\D/g, '').slice(0, 3) : v)))}
              />
            </div>
          ))}
        </div>
        <p className="hint" style={{ marginTop: 8 }}>
          {minutes(weekly)} a week. Be honest rather than ambitious: the plan fits your courses into this time and warns
          you early if they don’t fit.
        </p>
      </fieldset>
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <button className="btn">Continue</button>
      </div>
    </form>
  );
}

function CoursesStep({ onNext, onBack }: { onNext: () => void; onBack: () => void }) {
  const courses = useCourses();
  const list = courses.data ?? [];
  return (
    <div className="stack">
      {list.length > 0 && (
        <div className="panel" style={{ display: 'flex', flexWrap: 'wrap', gap: 14, alignItems: 'center' }}>
          <span className="small muted">In your semester:</span>
          {list.map((c) => (
            <CourseChip key={c.id} code={c.code} color={c.color} />
          ))}
        </div>
      )}
      <CatalogPicker />
      <AIImport mode="syllabus" />
      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
        <button className="btn ghost" onClick={onBack}>
          Back
        </button>
        <button className="btn" disabled={list.length === 0} onClick={onNext}>
          Continue
        </button>
      </div>
    </div>
  );
}

function ExamsStep({ onBack }: { onBack: () => void }) {
  const navigate = useNavigate();
  const invalidate = useInvalidatePlan();
  const toast = useToast();
  const finish = async () => {
    try {
      await actions.finishSetup();
      await invalidate();
      navigate('/today', { replace: true });
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };
  return (
    <div className="stack">
      <p className="muted">
        Exam dates make the plan sharper: each course is paced to be ready a few days before its tests. If your exam
        schedule isn’t out yet, skip this; the plan aims for the end of the semester until then.
      </p>
      <AIImport mode="exams" />
      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
        <button className="btn ghost" onClick={onBack}>
          Back
        </button>
        <button className="btn" onClick={finish}>
          Show my plan
        </button>
      </div>
    </div>
  );
}

/** Adding courses or dates after setup. */
export function ImportPage() {
  const [params] = useSearchParams();
  const exams = params.get('step') === 'exams';
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{exams ? 'Add exam dates' : 'Add courses'}</h1>
          <p>Changes go straight into your plan.</p>
        </div>
        <Link to="/semester" className="btn secondary">
          Back to semester
        </Link>
      </header>
      <div className="stack">
        {!exams && <CatalogPicker />}
        <AIImport mode={exams ? 'exams' : 'syllabus'} />
      </div>
    </div>
  );
}
