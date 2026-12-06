import { useMemo } from 'react';
import type { EventKind } from '../api/types';
import { courseColor } from '../lib/colors';
import { kindLabel, parseDay, shortDay } from '../lib/format';

export interface StripCourse {
  id: string;
  code: string;
  color: string;
}

export interface StripEvent {
  course_id: string | null;
  kind: EventKind;
  title: string;
  due_date: string;
  is_milestone: boolean;
  done: boolean;
}

export interface StripDay {
  day: string;
  by_course: Record<string, number>;
}

interface Props {
  start: string;
  end: string;
  today: string;
  courses: StripCourse[];
  events: StripEvent[];
  days: StripDay[];
  /** Minutes actually studied on past days, drawn muted behind the plan. */
  studied?: StripDay[];
  label?: string;
}

const WIDTH = 1000;
const GUTTER = 92;
const RIGHT = 18;
const TOP = 30;
const LANE = 42;

const DAY_MS = 86_400_000;
const BAR_MAX = LANE - 14;

const barHeight = (minutes: number, peak: number) => Math.min(BAR_MAX, Math.max(2, (minutes / peak) * BAR_MAX));

/**
 * The pace strip: one lane per course, from the first to the last day of the
 * semester. Grey bars before today are what the student actually studied; coloured
 * bars from today on are the minutes the plan puts into that course each day.
 * Circles are tests and exams, diamonds are projects and other deliverables.
 */
export function PaceStrip({ start, end, today, courses, events, days, studied = [], label }: Props) {
  const geometry = useMemo(() => {
    const t0 = parseDay(start).getTime();
    const total = Math.max(1, Math.round((parseDay(end).getTime() - t0) / DAY_MS) + 1);
    const inner = WIDTH - GUTTER - RIGHT;
    const x = (iso: string) => GUTTER + ((parseDay(iso).getTime() - t0) / DAY_MS / total) * inner;
    const dayWidth = inner / total;
    // Scale to a typical busy day, not the single longest one: a 3-hour cram session
    // would otherwise flatten every other bar. Taller bars are clipped at the lane.
    const values = [...days, ...studied].flatMap((d) => Object.values(d.by_course)).filter((v) => v > 0).sort((a, b) => a - b);
    const peak = Math.max(30, values[Math.floor(values.length * 0.95)] ?? 0);
    return { x, dayWidth, total, peak };
  }, [start, end, days, studied]);

  const height = TOP + courses.length * LANE + 8;
  const todayX = geometry.x(today);
  const weeks = Math.ceil(geometry.total / 7);

  const nextMilestone = (courseId: string) =>
    events
      .filter((e) => e.course_id === courseId && e.is_milestone && !e.done && e.due_date >= today)
      .sort((a, b) => a.due_date.localeCompare(b.due_date))[0];

  return (
    <div className="strip">
      <svg viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-labelledby="strip-title strip-desc">
        <title id="strip-title">{label ?? 'Pace strip'}</title>
        <desc id="strip-desc">
          Planned study minutes per course for each remaining day of the semester, with tests, exams and deliverables
          marked on each course’s lane.
        </desc>

        {/* past */}
        <rect x={GUTTER} y={TOP - 6} width={Math.max(0, todayX - GUTTER)} height={height - TOP + 2} fill="var(--surface-2)" opacity="0.7" />

        {/* weeks */}
        {Array.from({ length: weeks }, (_, w) => {
          const xx = GUTTER + w * 7 * geometry.dayWidth;
          return (
            <g key={w}>
              <line x1={xx} x2={xx} y1={TOP - 6} y2={height - 4} stroke="var(--rule)" strokeWidth="1" />
              {(weeks <= 16 || w % 2 === 0) && Math.abs(xx + 12 - todayX) > 34 && (
                <text x={xx + 4} y={TOP - 12} fontSize="11">
                  W{w + 1}
                </text>
              )}
            </g>
          );
        })}

        {courses.map((course, i) => {
          const base = TOP + (i + 1) * LANE - 10;
          const upcoming = nextMilestone(course.id);
          const color = courseColor(course.color);
          return (
            <g key={course.id}>
              <rect x="0" y={base - 13} width="10" height="10" rx="3" fill={color} />
              <text x="16" y={base - 4} fontSize="13" fontWeight="600" style={{ fill: 'var(--ink)' }}>
                {course.code}
              </text>
              <line x1={GUTTER} x2={WIDTH - RIGHT} y1={base} y2={base} stroke="var(--rule-strong)" strokeWidth="1" />
              {studied.map((d) => {
                const minutes = d.by_course[course.id] ?? 0;
                if (minutes <= 0 || d.day >= today) return null;
                const h = barHeight(minutes, geometry.peak);
                return (
                  <rect
                    key={`past-${d.day}`}
                    x={geometry.x(d.day) + 0.5}
                    y={base - h}
                    width={Math.max(1.4, geometry.dayWidth - 1.2)}
                    height={h}
                    rx="1"
                    fill="var(--ink-3)"
                    opacity="0.55"
                  >
                    <title>{`${course.code}: studied ${Math.round(minutes)} min on ${shortDay(d.day)}`}</title>
                  </rect>
                );
              })}
              {days.map((d) => {
                const minutes = d.by_course[course.id] ?? 0;
                if (minutes <= 0) return null;
                const h = barHeight(minutes, geometry.peak);
                return (
                  <rect
                    key={d.day}
                    x={geometry.x(d.day) + 0.5}
                    y={base - h}
                    width={Math.max(1.4, geometry.dayWidth - 1.2)}
                    height={h}
                    rx="1"
                    fill={color}
                    opacity="0.85"
                  >
                    <title>{`${course.code}: ${Math.round(minutes)} min planned on ${shortDay(d.day)}`}</title>
                  </rect>
                );
              })}
              {events
                .filter((e) => e.course_id === course.id)
                .map((e) => {
                  const ex = geometry.x(e.due_date) + geometry.dayWidth / 2;
                  const past = e.done || e.due_date < today;
                  const tip = `${course.code} ${e.title}, ${shortDay(e.due_date)}`;
                  if (!e.is_milestone) {
                    return (
                      <rect
                        key={`${e.title}-${e.due_date}`}
                        x={ex - 4.5}
                        y={base - 4.5}
                        width="9"
                        height="9"
                        transform={`rotate(45 ${ex} ${base})`}
                        fill="var(--surface)"
                        stroke={past ? 'var(--ink-3)' : color}
                        strokeWidth="2"
                      >
                        <title>{tip}</title>
                      </rect>
                    );
                  }
                  const final = e.kind === 'final_exam';
                  return (
                    <g key={`${e.title}-${e.due_date}`}>
                      <circle cx={ex} cy={base} r={final ? 7 : 5.5} fill="var(--surface)" stroke={past ? 'var(--ink-3)' : 'var(--ink)'} strokeWidth="2">
                        <title>{tip}</title>
                      </circle>
                      {final && <circle cx={ex} cy={base} r="2.6" fill={past ? 'var(--ink-3)' : 'var(--ink)'} />}
                    </g>
                  );
                })}
              {upcoming && (
                <text
                  x={Math.min(geometry.x(upcoming.due_date) + 10, WIDTH - RIGHT - 4)}
                  y={base - LANE + 22}
                  fontSize="11"
                  textAnchor={geometry.x(upcoming.due_date) > WIDTH - 140 ? 'end' : 'start'}
                >
                  {`${kindLabel[upcoming.kind] ?? upcoming.title}, ${shortDay(upcoming.due_date)}`}
                </text>
              )}
            </g>
          );
        })}

        {/* today */}
        <line x1={todayX} x2={todayX} y1={TOP - 20} y2={height - 2} stroke="var(--ink)" strokeWidth="1.5" />
        <rect x={todayX - 22} y={2} width="44" height="16" rx="8" fill="var(--ink)" />
        <text x={todayX} y={13.5} fontSize="10.5" fontWeight="600" textAnchor="middle" style={{ fill: 'var(--paper)' }}>
          Today
        </text>
      </svg>
    </div>
  );
}
