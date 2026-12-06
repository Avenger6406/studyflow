import { FileImage, ImagePlus, Search, Sparkles, Trash2, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react';
import { actions, useAIStatus, useCatalog, useCourses, useInvalidatePlan, usePlanMutation } from '../api/hooks';
import type { DraftAssessment, DraftCourse, EventKind, ImportDraft, Usage } from '../api/types';
import { kindLabel } from '../lib/format';
import { useToast } from './ui';

const MAX_IMAGES = 4;
const KINDS = Object.keys(kindLabel) as EventKind[];

/* ------------------------------------------------------------------ catalog */

export function CatalogPicker() {
  const [query, setQuery] = useState('');
  const catalog = useCatalog(query.trim());
  const courses = useCourses();
  const toast = useToast();
  const add = usePlanMutation((id: string) => actions.addFromCatalog(id));
  const added = new Set((courses.data ?? []).map((c) => c.code));
  return (
    <section className="panel" aria-labelledby="catalog-head">
      <div className="panel-head">
        <h2 id="catalog-head">From the course catalog</h2>
        <p>Free and instant: no AI needed</p>
      </div>
      <div className="field">
        <label htmlFor="catalog-q" className="sr-only">
          Search courses
        </label>
        <div style={{ position: 'relative' }}>
          <Search size={16} style={{ position: 'absolute', left: 12, top: 13, color: 'var(--ink-3)' }} aria-hidden="true" />
          <input
            id="catalog-q"
            className="input"
            style={{ paddingLeft: 36 }}
            placeholder="Course code or name, e.g. PRP201c"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>
      <ul className="rows" style={{ marginTop: 12 }}>
        {(catalog.data ?? []).slice(0, 8).map((entry) => (
          <li key={entry.id}>
            <div>
              <p className="primary">
                {entry.code} <span className="muted" style={{ fontWeight: 400 }}>{entry.name}</span>
              </p>
              <p className="secondary">
                {entry.chapters.length} chapters,{' '}
                {entry.source === 'import'
                  ? `imported and checked by ${entry.confirmations} ${entry.confirmations === 1 ? 'student' : 'students'}`
                  : 'sample structure: compare it with your syllabus'}
              </p>
            </div>
            <button
              className="btn secondary small"
              disabled={added.has(entry.code) || add.isPending}
              onClick={() =>
                add.mutate(entry.id, {
                  onSuccess: () => toast(`${entry.code} added`),
                  onError: (e) => toast((e as Error).message, 'error'),
                })
              }
            >
              {added.has(entry.code) ? 'Added' : 'Add'}
            </button>
          </li>
        ))}
        {catalog.data && catalog.data.length === 0 && (
          <li className="muted small">Not in the catalog yet. Import its syllabus below and it will be, for everyone.</li>
        )}
      </ul>
    </section>
  );
}

/* ------------------------------------------------------------------ AI import */

export function AIImport({ mode, onDone }: { mode: 'syllabus' | 'exams'; onDone?: () => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [text, setText] = useState('');
  const [source, setSource] = useState<'screenshot' | 'text'>('screenshot');
  const [draft, setDraft] = useState<ImportDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const status = useAIStatus();
  const toast = useToast();

  const addFiles = useCallback(
    (list: FileList | File[]) => {
      const images = Array.from(list).filter((f) => f.type.startsWith('image/'));
      if (!images.length) {
        toast('Only images can be imported: PNG, JPEG or WebP.', 'error');
        return;
      }
      setFiles((current) => [...current, ...images].slice(0, MAX_IMAGES));
      setSource('screenshot');
    },
    [toast],
  );

  useEffect(() => {
    const onPaste = (e: globalThis.ClipboardEvent) => {
      if (e.clipboardData?.files.length) addFiles(e.clipboardData.files);
    };
    window.addEventListener('paste', onPaste);
    return () => window.removeEventListener('paste', onPaste);
  }, [addFiles]);

  const read = async () => {
    setBusy(true);
    setError('');
    const form = new FormData();
    if (source === 'screenshot') files.forEach((f) => form.append('images', f));
    else form.append('text', text);
    try {
      setDraft(await actions.extract(form));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      void status.refetch();
    }
  };

  if (draft) {
    return (
      <DraftReview
        draft={draft}
        onCancel={() => setDraft(null)}
        onSaved={() => {
          setDraft(null);
          setFiles([]);
          setText('');
          onDone?.();
        }}
      />
    );
  }

  const ready = source === 'screenshot' ? files.length > 0 : text.trim().length > 20;
  const s = status.data;
  return (
    <section className="panel" aria-labelledby="import-head">
      <div className="panel-head">
        <h2 id="import-head">{mode === 'syllabus' ? 'From your syllabus' : 'From your exam schedule'}</h2>
        <div className="segmented" role="group" aria-label="Import from">
          <button aria-pressed={source === 'screenshot'} onClick={() => setSource('screenshot')}>
            Screenshot
          </button>
          <button aria-pressed={source === 'text'} onClick={() => setSource('text')}>
            Pasted text
          </button>
        </div>
      </div>
      <p className="small muted" style={{ marginBottom: 14 }}>
        {mode === 'syllabus'
          ? 'Screenshot the course page on FLM (course details, sessions and assessments), or copy and paste it. You check everything before it’s saved.'
          : 'Screenshot “View exam schedule” on FAP. Only the dates are kept; your name and student ID are never stored or shared.'}
      </p>

      {source === 'screenshot' ? (
        <>
          <div
            className={`dropzone ${over ? 'over' : ''}`}
            role="button"
            tabIndex={0}
            onClick={() => input.current?.click()}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
            onDragOver={(e: DragEvent) => {
              e.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(e: DragEvent) => {
              e.preventDefault();
              setOver(false);
              addFiles(e.dataTransfer.files);
            }}
          >
            <ImagePlus size={26} aria-hidden="true" />
            <p>
              <strong>Paste a screenshot</strong> (<span className="kbd">Ctrl</span> + <span className="kbd">V</span>), drop
              it here, or choose a file
            </p>
            <p className="hint">Up to {MAX_IMAGES} images, 5 MB each</p>
            <input
              ref={input}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              multiple
              hidden
              onChange={(e) => e.target.files && addFiles(e.target.files)}
            />
          </div>
          {files.length > 0 && (
            <div className="thumbs" style={{ marginTop: 12 }}>
              {files.map((f, i) => (
                <Thumb key={`${f.name}-${i}`} file={f} onRemove={() => setFiles(files.filter((_, j) => j !== i))} />
              ))}
            </div>
          )}
        </>
      ) : (
        <div className="field">
          <label htmlFor="paste">Syllabus text</label>
          <textarea id="paste" className="textarea" value={text} onChange={(e) => setText(e.target.value)} placeholder="Select everything on the FLM course page and paste it here." />
          <p className="hint">Pasted text works even without AI.</p>
        </div>
      )}

      {error && (
        <p className="error-text" role="alert" style={{ marginTop: 12 }}>
          {error}
        </p>
      )}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginTop: 16, flexWrap: 'wrap' }}>
        <p className="small faint">{s ? whoPays(s.own_key, s.operator_provider, s.imports_this_month, s.monthly_quota) : ''}</p>
        <button className="btn" disabled={!ready || busy} onClick={read}>
          <Sparkles size={16} aria-hidden="true" />
          {busy ? 'Reading…' : source === 'text' ? 'Read the text' : 'Read with AI'}
        </button>
      </div>
    </section>
  );
}

function whoPays(own: boolean, operator: string, used: number, quota: number): string {
  if (own) return 'Uses your own AI key.';
  if (operator === 'gemini' || operator === 'openai') return `${Math.max(0, quota - used)} of ${quota} free AI imports left this month.`;
  if (operator === 'replay') return 'This server has no AI key. Pasted text always works; for screenshots, add your own key in Settings.';
  return 'AI is off on this server. Pasted text still works.';
}

function Thumb({ file, onRemove }: { file: File; onRemove: () => void }) {
  const [url, setUrl] = useState<string>('');
  useEffect(() => {
    // A data URL needs no clean-up, unlike an object URL revoked by a StrictMode re-run.
    const reader = new FileReader();
    reader.onload = () => setUrl(typeof reader.result === 'string' ? reader.result : '');
    reader.readAsDataURL(file);
    return () => reader.abort();
  }, [file]);
  return (
    <figure>
      {url ? <img src={url} alt={file.name} /> : <FileImage aria-hidden="true" />}
      <button className="icon-btn" style={{ background: 'var(--surface)', width: 26, height: 26 }} aria-label={`Remove ${file.name}`} onClick={onRemove}>
        <X size={14} />
      </button>
    </figure>
  );
}

/* ------------------------------------------------------------------ review */

function usageLine(u: Usage): string {
  if (u.provider === 'rules') return 'Read without AI, at no cost.';
  if (u.provider === 'replay') return 'Demo: a stored result for this sample, no AI call.';
  const who = u.paid_by === 'user' ? 'on your key' : u.paid_by === 'operator' ? 'on StudyFlow’s key' : 'on a local model, free';
  const cost = u.cost_usd > 0 ? `, about $${u.cost_usd.toFixed(4)}` : '';
  return `Read by ${u.model} in ${(u.latency_ms / 1000).toFixed(1)} s ${who}: ${(u.input_tokens + u.output_tokens).toLocaleString()} tokens${cost}.`;
}

function DraftReview({ draft, onCancel, onSaved }: { draft: ImportDraft; onCancel: () => void; onSaved: () => void }) {
  const [courses, setCourses] = useState<DraftCourse[]>(draft.courses);
  const [share, setShare] = useState(draft.document_type === 'syllabus' && !draft.contains_personal_data);
  const [saving, setSaving] = useState(false);
  const invalidate = useInvalidatePlan();
  const toast = useToast();
  const canShare = draft.document_type === 'syllabus' && !draft.contains_personal_data;

  const update = (i: number, patch: Partial<DraftCourse>) => setCourses(courses.map((c, j) => (j === i ? { ...c, ...patch } : c)));

  // A course on an exam schedule that isn't in the semester yet comes from the catalog
  // first, so its dates attach to a real chapter list. Without a catalog entry it waits.
  const needsCourse = (c: DraftCourse) => !c.already_added && c.chapters.length === 0;
  const sendable = courses.filter((c) => !needsCourse(c) || c.catalog);

  const save = async () => {
    setSaving(true);
    try {
      for (const c of sendable) {
        if (needsCourse(c) && c.catalog) await actions.addFromCatalog(c.catalog.entry_id);
      }
      const result = await actions.commitImport({
        document_type: draft.document_type,
        contains_personal_data: draft.contains_personal_data,
        share_to_catalog: canShare && share,
        courses: sendable.map((c) => ({
          code: c.code,
          name: c.name,
          self_study_hours: c.self_study_hours,
          chapters: c.chapters.length ? c.chapters : [{ title: 'Course work', weight: 1 }],
          assessments: c.assessments,
        })),
      });
      await invalidate();
      const parts = [
        result.created.length ? `Added ${result.created.join(', ')}` : '',
        result.events_created ? `${result.events_created} dates saved` : '',
      ].filter(Boolean);
      toast(parts.join('. ') || 'Saved');
      onSaved();
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="review-head">
      <div className="panel-head">
        <h2 id="review-head">Check what was read</h2>
        <button className="btn ghost small" onClick={onCancel}>
          Start over
        </button>
      </div>
      <p className="small faint" style={{ marginBottom: 12 }}>
        {usageLine(draft.usage)}
      </p>
      {draft.warnings.length > 0 && (
        <div className="callout calm" style={{ marginBottom: 16 }}>
          <span aria-hidden="true">!</span>
          <ul style={{ margin: 0, paddingLeft: 16 }} className="small">
            {draft.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      )}
      {courses.length === 0 && <p className="muted">No course was found. Try a clearer screenshot, or paste the text.</p>}
      {courses.map((course, i) => (
        <div key={i} className="course-block">
          <div className="row-fields">
            <div className="field">
              <label htmlFor={`code-${i}`}>Code</label>
              <input id={`code-${i}`} className="input" value={course.code} onChange={(e) => update(i, { code: e.target.value })} />
            </div>
            <div className="field" style={{ gridColumn: 'span 2' }}>
              <label htmlFor={`name-${i}`}>Name</label>
              <input id={`name-${i}`} className="input" value={course.name} onChange={(e) => update(i, { name: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor={`hours-${i}`}>Self-study hours</label>
              <input
                id={`hours-${i}`}
                className="input num"
                inputMode="decimal"
                value={course.self_study_hours ?? ''}
                placeholder="not stated"
                onChange={(e) => update(i, { self_study_hours: e.target.value ? Number(e.target.value) || null : null })}
              />
            </div>
          </div>
          {course.already_added && (
            <p className="small muted" style={{ marginTop: 8 }}>
              {course.code} is already in your semester: only new dates will be added.
            </p>
          )}
          {needsCourse(course) &&
            (course.catalog ? (
              <p className="small muted" style={{ marginTop: 8 }}>
                {course.code} isn’t in your semester yet. It will be added from the catalog with these dates.
              </p>
            ) : (
              <p className="small error-text" style={{ marginTop: 8 }}>
                {course.code} isn’t in your semester or the catalog. Import its syllabus first; these dates are left out
                for now.
              </p>
            ))}
          {!course.already_added && course.chapters.length > 0 && (
            <ChapterTable chapters={course.chapters} onChange={(chapters) => update(i, { chapters })} />
          )}
          {course.assessments.length > 0 && (
            <AssessmentTable items={course.assessments} onChange={(assessments) => update(i, { assessments })} />
          )}
          <button className="btn ghost small" style={{ marginTop: 8 }} onClick={() => setCourses(courses.filter((_, j) => j !== i))}>
            <Trash2 size={14} aria-hidden="true" /> Don’t import {course.code || 'this course'}
          </button>
        </div>
      ))}
      {canShare && (
        <label style={{ display: 'flex', gap: 10, alignItems: 'flex-start', marginTop: 8 }} className="small">
          <input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} />
          <span>
            Share this course structure with other students (chapters and assessment weights only, nothing personal). The
            next student taking this course adds it without an AI call.
          </span>
        </label>
      )}
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 16 }}>
        <button className="btn" disabled={saving || sendable.length === 0} onClick={save}>
          {saving ? 'Saving…' : 'Save to my semester'}
        </button>
      </div>
    </section>
  );
}

function ChapterTable({ chapters, onChange }: { chapters: DraftCourse['chapters']; onChange: (c: DraftCourse['chapters']) => void }) {
  return (
    <table className="table" style={{ marginTop: 14 }}>
      <caption className="sr-only">Chapters</caption>
      <thead>
        <tr>
          <th style={{ width: 36 }}>#</th>
          <th>Chapter</th>
          <th style={{ width: 130 }}>Effort</th>
          <th style={{ width: 40 }} />
        </tr>
      </thead>
      <tbody>
        {chapters.map((ch, k) => (
          <tr key={k}>
            <td className="num faint">{k + 1}</td>
            <td>
              <input
                className="input"
                aria-label={`Chapter ${k + 1} title`}
                value={ch.title}
                onChange={(e) => onChange(chapters.map((c, j) => (j === k ? { ...c, title: e.target.value } : c)))}
              />
            </td>
            <td>
              <select
                className="select"
                aria-label={`Chapter ${k + 1} effort`}
                value={ch.weight <= 0.75 ? '0.5' : ch.weight >= 1.5 ? '2' : '1'}
                onChange={(e) => onChange(chapters.map((c, j) => (j === k ? { ...c, weight: Number(e.target.value) } : c)))}
              >
                <option value="0.5">Light</option>
                <option value="1">Normal</option>
                <option value="2">Heavy</option>
              </select>
            </td>
            <td>
              <button className="icon-btn" aria-label={`Remove chapter ${k + 1}`} onClick={() => onChange(chapters.filter((_, j) => j !== k))}>
                <X size={15} />
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function AssessmentTable({ items, onChange }: { items: DraftAssessment[]; onChange: (a: DraftAssessment[]) => void }) {
  const set = (k: number, patch: Partial<DraftAssessment>) => onChange(items.map((a, j) => (j === k ? { ...a, ...patch } : a)));
  const total = items.reduce((sum, a) => sum + (a.weight_percent ?? 0), 0);
  return (
    <table className="table" style={{ marginTop: 14 }}>
      <caption className="sr-only">Assessments</caption>
      <thead>
        <tr>
          <th>Assessment</th>
          <th style={{ width: 150 }}>Type</th>
          <th style={{ width: 90 }}>Weight</th>
          <th style={{ width: 160 }}>Date</th>
          <th style={{ width: 40 }} />
        </tr>
      </thead>
      <tbody>
        {items.map((a, k) => (
          <tr key={k}>
            <td>
              <input className="input" aria-label="Assessment name" value={a.title} onChange={(e) => set(k, { title: e.target.value })} />
            </td>
            <td>
              <select className="select" aria-label="Assessment type" value={a.kind} onChange={(e) => set(k, { kind: e.target.value as EventKind })}>
                {KINDS.map((kind) => (
                  <option key={kind} value={kind}>
                    {kindLabel[kind]}
                  </option>
                ))}
              </select>
            </td>
            <td>
              <input
                className="input num"
                aria-label="Weight in percent"
                inputMode="decimal"
                value={a.weight_percent ?? ''}
                onChange={(e) => set(k, { weight_percent: e.target.value ? Number(e.target.value) || null : null })}
              />
            </td>
            <td>
              <input className="input" type="date" aria-label="Date" value={a.due_date ?? ''} onChange={(e) => set(k, { due_date: e.target.value || null })} />
            </td>
            <td>
              <button className="icon-btn" aria-label="Remove assessment" onClick={() => onChange(items.filter((_, j) => j !== k))}>
                <X size={15} />
              </button>
            </td>
          </tr>
        ))}
      </tbody>
      {total > 0 && (
        <tfoot>
          <tr>
            <td colSpan={2} className="small muted">
              Total weight
            </td>
            <td className={`num small ${Math.abs(total - 100) > 5 ? 'error-text' : 'muted'}`}>{total}%</td>
            <td colSpan={2} className="small faint">
              Undated items wait for your exam schedule.
            </td>
          </tr>
        </tfoot>
      )}
    </table>
  );
}
