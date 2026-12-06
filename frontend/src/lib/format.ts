const dayFormat = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });
const longDayFormat = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });

/** Parses YYYY-MM-DD as a calendar date (no time zone shift). */
export function parseDay(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1, 12));
}

export const shortDay = (iso: string) => dayFormat.format(parseDay(iso));
export const longDay = (iso: string) => longDayFormat.format(parseDay(iso));

export function minutes(value: number): string {
  const total = Math.max(0, Math.round(value));
  if (total < 60) return `${total} min`;
  const h = Math.floor(total / 60);
  const m = total % 60;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

export function hours(value: number): string {
  const h = value / 60;
  return h >= 10 ? `${Math.round(h)} h` : `${h.toFixed(1).replace(/\.0$/, '')} h`;
}

export function daysLeft(n: number): string {
  if (n < -1) return `${-n} days overdue`;
  if (n === -1) return 'yesterday';
  if (n === 0) return 'today';
  if (n === 1) return 'tomorrow';
  if (n < 14) return `in ${n} days`;
  return `in ${Math.round(n / 7)} weeks`;
}

export function percent(value: number, digits = 0): string {
  return `${(value * 100).toFixed(digits)}%`;
}

/** A full sentence about the student's pace in one course. */
export function paceSentence(factor: number): string {
  if (factor >= 1.08) return `You take ${factor.toFixed(1)}× the planned time here`;
  if (factor <= 0.92) return `You’re ${Math.round((1 - factor) * 100)}% faster than planned here`;
  return 'You work about as fast as planned here';
}

export const paceStatusLabel: Record<string, string> = {
  on_track: 'On track',
  tight: 'Tight',
  at_risk: 'At risk',
  done: 'Done',
};

/** "1.3× the planned time" style pace wording. */
export function paceWords(factor: number): string {
  if (factor >= 1.08) return `${factor.toFixed(1)}× the planned time`;
  if (factor <= 0.92) return `${Math.round((1 - factor) * 100)}% faster than planned`;
  return 'about as planned';
}

export const kindLabel: Record<string, string> = {
  quiz: 'Quiz',
  progress_test: 'Progress test',
  practical_exam: 'Practical exam',
  final_exam: 'Final exam',
  assignment: 'Assignment',
  project: 'Project',
  presentation: 'Presentation',
  report: 'Report',
  video: 'Video',
  other: 'Other',
};

export function greeting(now = new Date()): string {
  const h = now.getHours();
  if (h < 5) return 'Still up';
  if (h < 12) return 'Good morning';
  if (h < 18) return 'Good afternoon';
  return 'Good evening';
}

export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const mm = String(m).padStart(2, '0');
  const ss = String(r).padStart(2, '0');
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function firstName(displayName: string): string {
  const parts = displayName.trim().split(/\s+/);
  // Vietnamese names put the given name last ("Cao Sơn Tùng Dương" -> "Dương").
  return parts.length > 1 && /[À-ỹ]/.test(displayName) ? (parts.at(-1) ?? displayName) : (parts[0] ?? displayName);
}

/** Local calendar day (YYYY-MM-DD) of an ISO timestamp, in the browser's time zone. */
export function localIso(timestamp: string): string {
  const d = new Date(timestamp);
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${mm}-${dd}`;
}

/** "1–8, 10" for a sorted list of chapter numbers. */
export function ranges(numbers: number[]): string {
  const parts: string[] = [];
  let start: number | undefined;
  let prev: number | undefined;
  for (const n of [...numbers].sort((a, b) => a - b)) {
    if (start === undefined || prev === undefined) {
      start = prev = n;
    } else if (n === prev + 1) {
      prev = n;
    } else {
      parts.push(start === prev ? `${start}` : `${start}–${prev}`);
      start = prev = n;
    }
  }
  if (start !== undefined && prev !== undefined) parts.push(start === prev ? `${start}` : `${start}–${prev}`);
  return parts.join(', ');
}
