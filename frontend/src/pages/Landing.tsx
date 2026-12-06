import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { post } from '../api/client';
import { keys, useMe } from '../api/hooks';
import type { EventKind, User } from '../api/types';
import sampleJson from '../assets/sample-plan.json';
import { PaceStrip } from '../components/PaceStrip';
import { CourseChip, Logo, useToast } from '../components/ui';
import { longDay, minutes } from '../lib/format';

/** Real planner output for the demo student on a fixed day (backend/scripts/export_sample_plan.py). */
interface SamplePlan {
  semester: { name: string; start: string; end: string; today: string; week: number; weeks: number };
  courses: { id: string; code: string; name: string; color: string }[];
  events: { course_id: string | null; kind: EventKind; title: string; due_date: string; is_milestone: boolean; done: boolean }[];
  days: { day: string; by_course: Record<string, number> }[];
  studied: { day: string; by_course: Record<string, number> }[];
  today: {
    required_minutes: number;
    items: { course_code: string; course_color: string; chapter_title: string; minutes: number }[];
  };
}

const sample = sampleJson as unknown as SamplePlan;

/** Results from eval/run_planners.py: 300 simulated semesters, same students and effort for every planner. */
const PLANNERS = [
  { name: 'Original SWR302 design', ready: '77.8%', worst: '93.1%', gap: '26 days' },
  { name: 'Same minutes for every course', ready: '79.0%', worst: '93.3%', gap: '11 days' },
  { name: 'Nearest exam first', ready: '95.4%', worst: '97.0%', gap: '31 days' },
  { name: 'StudyFlow', ready: '92.3%', worst: '97.2%', gap: '10 days', ours: true },
];

export function LandingPage() {
  const me = useMe();
  const client = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const [starting, setStarting] = useState(false);

  const startDemo = async () => {
    setStarting(true);
    try {
      const user = await post<User>('/auth/demo');
      client.setQueryData(keys.me, user);
      navigate('/today');
    } catch (e) {
      toast((e as Error).message, 'error');
      setStarting(false);
    }
  };

  const demoButton = (className: string) => (
    <button className={`btn ${className}`} onClick={startDemo} disabled={starting}>
      {starting ? 'Opening the demo…' : 'Try the demo'}
    </button>
  );

  return (
    <div className="landing">
      <header className="landing-nav">
        <Link to="/" className="brand">
          <Logo />
          StudyFlow
        </Link>
        <nav aria-label="Account">
          {me.data ? (
            <Link className="btn" to="/today">
              Open StudyFlow
            </Link>
          ) : (
            <>
              <Link className="btn ghost" to="/signin">
                Sign in
              </Link>
              {demoButton('nav-demo')}
            </>
          )}
        </nav>
      </header>

      <main id="main">
        <section className="hero">
          <h1>
            Every course, <br />
            on pace for its exams.
          </h1>
          <p className="lead">
            Add your courses and exam dates once. Every day StudyFlow tells you which chapters to study and for how
            long, learns how fast you really work in each course, and warns you weeks ahead when the semester stops
            fitting.
          </p>
          <div className="cta">
            {demoButton('large')}
            <Link className="btn secondary large" to="/signup">
              Create an account
            </Link>
          </div>
          <p className="small muted">The demo is a made-up student in week 10 of the Fall 2026 semester. No sign-up needed.</p>
        </section>

        <figure className="shot">
          <div className="shot-top">
            <div>
              <p className="small muted">
                {longDay(sample.semester.today)}, week {sample.semester.week} of {sample.semester.weeks}
              </p>
              <p className="focus-line" style={{ marginTop: 8 }}>
                <span className="highlighter num">{minutes(sample.today.required_minutes)}</span> keeps every course on
                track today.
              </p>
            </div>
            <ul className="shot-plan" aria-label="Today’s plan">
              {sample.today.items.map((item) => (
                <li key={item.course_code}>
                  <CourseChip code={item.course_code} color={item.course_color} />
                  <span className="shot-title">{item.chapter_title}</span>
                  <span className="num small muted">{minutes(item.minutes)}</span>
                </li>
              ))}
            </ul>
          </div>
          <PaceStrip
            start={sample.semester.start}
            end={sample.semester.end}
            today={sample.semester.today}
            courses={sample.courses}
            events={sample.events}
            days={sample.days}
            studied={sample.studied}
            label="The demo student’s semester: what they studied, and what the plan asks for until each exam"
          />
          <figcaption>
            The demo student’s semester as the planner sees it. Grey bars are what they studied; coloured bars are the
            minutes the plan gives each course until its exams. Rings mark tests and exams.
          </figcaption>
        </figure>

        <section className="day" aria-labelledby="day-head">
          <h2 id="day-head">A day with StudyFlow</h2>
          <ol className="day-steps">
            <li>
              <h3>Open Today</h3>
              <p>
                One number: the minutes that keep every course on track, split into chapters in syllabus order. Anything
                beyond it is optional.
              </p>
            </li>
            <li>
              <h3>Study with the timer</h3>
              <p>
                Start a chapter and end the session with what happened: you finished it, finished today’s part, or
                stopped early.
              </p>
            </li>
            <li>
              <h3>The plan adjusts</h3>
              <p>
                StudyFlow learns your pace in each course, spreads missed work over the coming days and tells you early
                when an exam is at risk.
              </p>
            </li>
          </ol>
        </section>

        <section className="cost" aria-labelledby="cost-head">
          <div>
            <h2 id="cost-head">Where AI fits, and what it costs</h2>
            <p>
              Typing in a syllabus is the step students skip, so StudyFlow reads it from a screenshot. That is the only
              job AI does. Planning never waits for a model or runs up a bill.
            </p>
          </div>
          <dl>
            <div>
              <dt>Daily planning uses no AI</dt>
              <dd>The plan, your pace and the semester forecast are plain computation on the server, ready in milliseconds.</dd>
            </div>
            <div>
              <dt>A course is read once, for everyone</dt>
              <dd>
                A checked syllabus goes into a shared catalog without any personal data, so the next student in that
                course adds it with no AI call.
              </dd>
            </div>
            <div>
              <dt>The cost has a ceiling</dt>
              <dd>
                Each account has a monthly number of imports on the server’s key. With your own free Gemini key imports
                are unlimited, and a server can run a local model that costs nothing per call.
              </dd>
            </div>
            <div>
              <dt>You check before it counts</dt>
              <dd>Nothing read by AI reaches your plan until you have looked at it and saved it.</dd>
            </div>
          </dl>
        </section>

        <section className="evidence" aria-labelledby="evidence-head">
          <div>
            <h2 id="evidence-head">Tested on 300 simulated semesters</h2>
            <p className="muted">
              Same students, same study time, four ways to plan. Studying the nearest exam first prepares a few more
              tests, but leaves a course untouched for a month before its final. StudyFlow keeps every course moving.
            </p>
            <p className="small" style={{ marginTop: 12 }}>
              <a href="https://github.com/Avenger6406/studyflow/tree/main/eval">How the experiments work</a>
            </p>
          </div>
          <div className="table-scroll">
          <table>
            <caption className="sr-only">Planner comparison on 300 simulated semesters</caption>
            <thead>
              <tr>
                <th scope="col">Planner</th>
                <th scope="col" className="num">
                  Tests fully prepared
                </th>
                <th scope="col" className="num">
                  Weakest course at its final
                </th>
                <th scope="col" className="num">
                  Longest break before an exam
                </th>
              </tr>
            </thead>
            <tbody>
              {PLANNERS.map((p) => (
                <tr key={p.name} className={p.ours ? 'ours' : undefined}>
                  <th scope="row">{p.name}</th>
                  <td className="num">{p.ready}</td>
                  <td className="num">{p.worst}</td>
                  <td className="num">{p.gap}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </section>
      </main>

      <footer className="footer">
        <span>StudyFlow rebuilds a software requirements course project from FPT University.</span>
        <a href="https://github.com/Avenger6406/studyflow">Source and experiments on GitHub</a>
      </footer>
    </div>
  );
}
