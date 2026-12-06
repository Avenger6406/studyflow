import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { del, get, patch, post, put } from './client';
import type {
  AIStatus,
  CatalogEntry,
  Course,
  ForecastDay,
  ImportDraft,
  Insights,
  Semester,
  StudyEvent,
  StudiedDay,
  StudySession,
  Today,
  User,
} from './types';

export const keys = {
  me: ['me'] as const,
  semester: ['semester'] as const,
  today: ['today'] as const,
  courses: ['courses'] as const,
  events: ['events'] as const,
  forecast: ['forecast'] as const,
  studied: ['studied'] as const,
  insights: ['insights'] as const,
  ai: ['ai'] as const,
  catalog: (q: string) => ['catalog', q] as const,
};

/** The signed-in user, or null for a visitor. /auth/session answers 200 either way. */
export function useMe() {
  return useQuery({
    queryKey: keys.me,
    queryFn: async () => (await get<{ user: User | null }>('/auth/session')).user,
    staleTime: 60_000,
  });
}

/** The semester, or null before setup. */
export const useSemester = () => useQuery({ queryKey: keys.semester, queryFn: () => get<Semester | null>('/semester') });
export const useToday = () => useQuery({ queryKey: keys.today, queryFn: () => get<Today>('/today'), refetchInterval: 60_000 });
export const useCourses = () => useQuery({ queryKey: keys.courses, queryFn: () => get<Course[]>('/courses') });
export const useEvents = () => useQuery({ queryKey: keys.events, queryFn: () => get<StudyEvent[]>('/events') });
export const useForecast = () => useQuery({ queryKey: keys.forecast, queryFn: () => get<ForecastDay[]>('/semester/forecast') });
export const useStudied = () => useQuery({ queryKey: keys.studied, queryFn: () => get<StudiedDay[]>('/semester/studied') });
export const useInsights = () => useQuery({ queryKey: keys.insights, queryFn: () => get<Insights>('/insights') });
export const useAIStatus = () => useQuery({ queryKey: keys.ai, queryFn: () => get<AIStatus>('/settings/ai') });
export const useCatalog = (q: string) =>
  useQuery({ queryKey: keys.catalog(q), queryFn: () => get<CatalogEntry[]>(`/catalog?q=${encodeURIComponent(q)}`) });

/** Anything that changes the plan refreshes every planning view. */
export function useInvalidatePlan() {
  const client = useQueryClient();
  return () =>
    Promise.all(
      [keys.today, keys.courses, keys.events, keys.forecast, keys.studied, keys.insights, keys.semester, keys.me].map((key) =>
        client.invalidateQueries({ queryKey: key }),
      ),
    );
}

export function usePlanMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const invalidate = useInvalidatePlan();
  return useMutation({ mutationFn: fn, onSuccess: () => invalidate() });
}

export const actions = {
  startSession: (chapterId: string, minutes: number) =>
    post<StudySession>('/sessions', { chapter_id: chapterId, planned_minutes: minutes }),
  finishSession: (id: string, outcome: 'finish_chapter' | 'finish_part' | 'stop', actual?: number) =>
    post<StudySession>(`/sessions/${id}/finish`, actual === undefined ? { outcome } : { outcome, actual_minutes: actual }),
  cancelSession: (id: string) => del<void>(`/sessions/${id}`),
  postpone: (chapterId: string, days = 1) => post<Today>(`/chapters/${chapterId}/postpone`, { days }),
  chapterAction: (chapterId: string, action: 'skip' | 'restore' | 'reopen' | 'complete') =>
    post<Course[]>(`/chapters/${chapterId}/${action}`),
  renameChapter: (chapterId: string, title: string) => patch<Course[]>(`/chapters/${chapterId}`, { title }),
  deleteCourse: (id: string) => del<void>(`/courses/${id}`),
  updateCourse: (id: string, body: { name?: string; color?: string }) => patch<Course[]>(`/courses/${id}`, body),
  addFromCatalog: (entryId: string) => post<Course[]>(`/courses/from-catalog/${entryId}`),
  addEvent: (body: Record<string, unknown>) => post<StudyEvent>('/events', body),
  updateEvent: (id: string, body: Record<string, unknown>) => patch<StudyEvent>(`/events/${id}`, body),
  deleteEvent: (id: string) => del<void>(`/events/${id}`),
  saveSemester: (body: Record<string, unknown>) => put<Semester>('/semester', body),
  finishSetup: () => post<Semester>('/semester/onboarded'),
  setOverride: (day: string, minutes: number) => put<Semester>('/semester/capacity-override', { day, minutes }),
  clearOverride: (day: string) => del<Semester>(`/semester/capacity-override/${day}`),
  extract: (form: FormData) => post<ImportDraft>('/import/extract', form),
  commitImport: (body: Record<string, unknown>) =>
    post<{ created: string[]; updated: string[]; events_created: number; shared: number }>('/import/commit', body),
};
