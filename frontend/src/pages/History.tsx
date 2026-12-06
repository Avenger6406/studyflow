import { useCourses, useInsights } from '../api/hooks';
import { CourseChip, ErrorState, PageSkeleton } from '../components/ui';
import { localIso, minutes, paceWords, percent, shortDay } from '../lib/format';

export function HistoryPage() {
  const insights = useInsights();
  const courses = useCourses();
  if (insights.isPending) return <PageSkeleton />;
  if (insights.isError) return <ErrorState message={insights.error.message} retry={() => insights.refetch()} />;
  const i = insights.data;
  const chapterNames = new Map(
    (courses.data ?? []).flatMap((c) => c.chapters.map((ch) => [ch.id, { course: c, title: ch.title }] as const)),
  );
  const byDay = new Map<string, typeof i.history>();
  for (const s of i.history) {
    const day = localIso(s.started_at);
    byDay.set(day, [...(byDay.get(day) ?? []), s]);
  }
  const peak = Math.max(60, ...i.daily.map((d) => Math.max(d.minutes, d.planned)));

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>History</h1>
          <p>What you studied, and what StudyFlow has learned about your pace.</p>
        </div>
      </header>

      <div className="stats" role="list">
        <div role="listitem">
          <p className="value">{minutes(i.minutes_this_week)}</p>
          <p className="caption">studied this week</p>
        </div>
        <div role="listitem">
          <p className="value num">
            {i.chapters_done}/{i.chapters_total}
          </p>
          <p className="caption">chapters finished</p>
        </div>
        <div role="listitem">
          <p className="value">{i.adherence === null ? '–' : percent(i.adherence)}</p>
          <p className="caption">of planned minutes done</p>
        </div>
        <div role="listitem">
          <p className="value num">{i.streak_days}</p>
          <p className="caption">{i.streak_days === 1 ? 'day in a row' : 'days in a row'}</p>
        </div>
      </div>

      <section className="panel" style={{ marginTop: 16 }} aria-labelledby="last-weeks">
        <div className="panel-head">
          <h2 id="last-weeks">Last four weeks</h2>
          <p>Bars: minutes studied. Ticks: minutes the plan asked for.</p>
        </div>
        <svg viewBox={`0 0 ${i.daily.length * 24} 140`} width="100%" role="img" aria-label="Minutes studied per day for the last four weeks">
          {i.daily.map((d, k) => {
            const h = (d.minutes / peak) * 112;
            const p = (d.planned / peak) * 112;
            return (
              <g key={d.day}>
                <rect x={k * 24 + 4} y={120 - h} width="16" height={Math.max(h, d.minutes > 0 ? 2 : 0)} rx="3" fill="var(--ink)">
                  <title>{`${shortDay(d.day)}: ${Math.round(d.minutes)} min studied, ${d.planned} min planned`}</title>
                </rect>
                {d.planned > 0 && <rect x={k * 24 + 2} y={120 - p - 1} width="20" height="2.5" rx="1" fill="var(--blue)" />}
                {(k % 7 === 0 || k === i.daily.length - 1) && (
                  <text
                    x={k === i.daily.length - 1 ? k * 24 + 22 : k * 24 + 2}
                    y="136"
                    fontSize="9"
                    textAnchor={k === i.daily.length - 1 ? 'end' : 'start'}
                    style={{ fill: 'var(--ink-3)' }}
                  >
                    {shortDay(d.day).replace(/^\w+ /, '')}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </section>

      <div className="split" style={{ marginTop: 16 }}>
        <section className="panel" aria-labelledby="pace-head">
          <div className="panel-head">
            <h2 id="pace-head">Your pace by course</h2>
          </div>
          <p className="small muted" style={{ marginBottom: 12 }}>
            Learned from finished work. A timer left running overnight barely moves it, and a new course starts from
            your overall pace.
          </p>
          <ul className="rows">
            {i.courses.map((c) => (
              <li key={c.course_id}>
                <div>
                  <p className="primary">
                    <CourseChip code={c.code} color={c.color} />
                  </p>
                  <p className="secondary">
                    {c.pace_samples >= 3
                      ? `${paceWords(c.pace_factor)}, from ${c.pace_samples} sessions`
                      : 'Still learning your pace'}
                  </p>
                </div>
                <span className="num small muted">{minutes(c.minutes)}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel" aria-labelledby="sessions-head">
          <div className="panel-head">
            <h2 id="sessions-head">Sessions</h2>
            <p className="num">{i.sessions} in total</p>
          </div>
          {i.history.length === 0 ? (
            <p className="muted small">Sessions you finish appear here.</p>
          ) : (
            <div style={{ maxHeight: 420, overflowY: 'auto' }}>
              {[...byDay.entries()].slice(0, 14).map(([day, sessions]) => (
                <div key={day} style={{ marginBottom: 12 }}>
                  <p className="small faint" style={{ marginBottom: 4 }}>
                    {shortDay(day)}
                  </p>
                  <ul className="rows">
                    {sessions.map((s) => {
                      const info = chapterNames.get(s.chapter_id);
                      return (
                        <li key={s.id}>
                          <div>
                            <p className="primary small">{info ? `${info.course.code}: ${info.title}` : 'Chapter'}</p>
                            <p className="secondary">
                              {s.outcome === 'finish_chapter'
                                ? 'Finished the chapter'
                                : s.outcome === 'finish_part'
                                  ? 'Finished the planned part'
                                  : 'Stopped early'}
                            </p>
                          </div>
                          <span className="num small muted">{minutes(s.actual_minutes ?? 0)}</span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
