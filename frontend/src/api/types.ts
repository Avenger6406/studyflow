// Mirrors backend/src/studyflow/schemas.py. Dates are ISO strings (YYYY-MM-DD).

export type EventKind =
  | 'quiz'
  | 'progress_test'
  | 'practical_exam'
  | 'final_exam'
  | 'assignment'
  | 'project'
  | 'presentation'
  | 'report'
  | 'video'
  | 'other';

export type Urgency = 'done' | 'quiet' | 'notice' | 'warning' | 'urgent' | 'overdue';
export type PaceStatus = 'done' | 'on_track' | 'tight' | 'at_risk';

export interface User {
  id: string;
  email: string;
  display_name: string;
  is_demo: boolean;
  onboarded: boolean;
  has_ai_key: boolean;
}

export interface Semester {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
  timezone: string;
  weekday_minutes: number[];
  capacity_overrides: Record<string, number>;
  onboarded: boolean;
  today: string;
}

export interface Chapter {
  id: string;
  order: number;
  title: string;
  weight: number;
  baseline_minutes: number;
  remaining_baseline: number;
  status: 'pending' | 'in_progress' | 'completed' | 'skipped';
  delay_count: number;
  postponed_until: string | null;
  progress: number;
}

export interface UndatedAssessment {
  kind: EventKind;
  title: string;
  weight_percent: number | null;
  covers_through_chapter: number | null;
}

export interface Course {
  id: string;
  code: string;
  name: string;
  color: string;
  self_study_hours: number;
  chapters: Chapter[];
  undated_assessments: UndatedAssessment[];
  pace_factor: number;
  pace_low: number;
  pace_high: number;
  pace_samples: number;
  remaining_minutes: number;
  progress: number;
}

export interface StudyEvent {
  id: string;
  course_id: string | null;
  kind: EventKind;
  title: string;
  due_date: string;
  covers_through_order: number | null;
  weight_percent: number | null;
  done: boolean;
  is_milestone: boolean;
  urgency: Urgency;
  days_left: number;
}

export interface PlanItem {
  chapter_id: string;
  chapter_title: string;
  chapter_order: number;
  chapter_progress: number;
  course_id: string;
  course_code: string;
  course_color: string;
  minutes: number;
  finishes_chapter: boolean;
  kind: 'required' | 'ahead';
  reason: string;
  target_event_id: string | null;
  delay_count: number;
  done_today: boolean;
}

export interface Target {
  event_id: string | null;
  title: string;
  due: string;
  target: string;
}

export interface CoursePace {
  course_id: string;
  course_code: string;
  remaining_minutes: number;
  share: number;
  minutes_per_day: number;
  status: PaceStatus;
  binding: Target | null;
}

export interface Overload {
  needed_per_day: number;
  available_per_day: number;
  course_code: string | null;
  target: Target | null;
}

export interface StudySession {
  id: string;
  chapter_id: string;
  course_id: string;
  started_at: string;
  ended_at: string | null;
  planned_minutes: number;
  actual_minutes: number | null;
  outcome: 'finish_chapter' | 'finish_part' | 'stop' | null;
  pace_ratio: number | null;
}

export interface Today {
  day: string;
  capacity: number;
  available: number;
  studied_minutes: number;
  load: number;
  items: PlanItem[];
  paces: CoursePace[];
  overload: Overload | null;
  reminders: StudyEvent[];
  upcoming: StudyEvent[];
  active_session: StudySession | null;
  completed_today: StudySession[];
  semester_progress: number;
  week_of_semester: number;
  weeks_in_semester: number;
}

export interface ForecastDay {
  day: string;
  capacity: number;
  required: number;
  ahead: number;
  load: number;
  by_course: Record<string, number>;
}

export interface StudiedDay {
  day: string;
  by_course: Record<string, number>;
}

export interface Insights {
  total_minutes: number;
  minutes_this_week: number;
  sessions: number;
  chapters_done: number;
  chapters_total: number;
  completion_rate: number;
  average_per_study_day: number;
  streak_days: number;
  adherence: number | null;
  daily: { day: string; minutes: number; planned: number }[];
  courses: {
    course_id: string;
    code: string;
    color: string;
    minutes: number;
    chapters_done: number;
    chapters_total: number;
    pace_factor: number;
    pace_low: number;
    pace_high: number;
    pace_samples: number;
  }[];
  history: StudySession[];
}

export interface DraftChapter {
  title: string;
  weight: number;
}

export interface DraftAssessment {
  kind: EventKind;
  title: string;
  weight_percent: number | null;
  due_date: string | null;
  covers_through_chapter: number | null;
}

export interface DraftCourse {
  code: string;
  name: string;
  self_study_hours: number | null;
  chapters: DraftChapter[];
  assessments: DraftAssessment[];
  already_added: boolean;
  catalog: { entry_id: string; confirmations: number } | null;
}

export interface Usage {
  provider: string;
  model: string;
  paid_by: 'operator' | 'user' | 'none';
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
}

export interface ImportDraft {
  document_type: 'syllabus' | 'exam_schedule' | 'timetable' | 'other';
  contains_personal_data: boolean;
  courses: DraftCourse[];
  warnings: string[];
  usage: Usage;
}

export interface CatalogEntry {
  id: string;
  code: string;
  name: string;
  self_study_hours: number | null;
  chapters: { title: string; weight: number }[];
  assessments: UndatedAssessment[];
  confirmations: number;
  source: 'sample' | 'import' | 'seed';
}

export interface AIStatus {
  operator_provider: string;
  operator_model: string;
  own_key: boolean;
  own_provider: string | null;
  own_key_hint: string | null;
  own_model: string | null;
  imports_this_month: number;
  monthly_quota: number;
  spent_usd_this_month: number;
}
