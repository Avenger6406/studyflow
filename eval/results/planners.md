# Experiment 2: planners

300 random semesters (4-6 courses, progress tests, practical and final exams). Same student, same effort, same random seed for every planner. Mean with 95 % confidence interval. Higher is better, except the last two columns. The gap counts study days on which a course with open work and an upcoming test got no study at all (spaced practice needs it to stay low).

| planner | Exam material ready on time | Tests and exams fully prepared | Progress tests fully prepared | Worst course at its final exam | Work left for the last 2 weeks | Longest gap in a course before its exam |
|---|---:|---:|---:|---:|---:|---:|
| Fixed timetable (equal split) | 92.9 % ± 0.8 | 79.0 % ± 1.7 | 65.4 % ± 2.2 | 93.3 % ± 2.2 | 2.5 % ± 0.8 | 10.6 days ± 0.6 |
| Earliest deadline first | 98.6 % ± 0.4 | 95.4 % ± 1.2 | 94.5 % ± 1.3 | 97.0 % ± 1.3 | 2.0 % ± 0.7 | 31.1 days ± 1.2 |
| v1 spec (pressures + avg-of-5) | 92.3 % ± 1.0 | 77.8 % ± 2.0 | 64.2 % ± 2.4 | 93.1 % ± 2.1 | 3.8 % ± 1.0 | 25.9 days ± 1.3 |
| v2 planner + v1 estimator | 97.8 % ± 0.6 | 89.7 % ± 2.3 | 87.7 % ± 2.4 | 96.0 % ± 1.3 | 3.3 % ± 0.9 | 9.2 days ± 0.8 |
| v2 (pace planner + Bayesian) | 98.5 % ± 0.5 | 92.3 % ± 1.9 | 90.7 % ± 2.0 | 97.2 % ± 1.1 | 2.5 % ± 0.8 | 10.4 days ± 0.7 |

Students slower than the syllabus in at least one course (pace > 1.3): 189 of 300. Worst course at its final exam for them:

- Fixed timetable (equal split): 89.4 % ± 3.4
- Earliest deadline first: 95.3 % ± 2.0
- v1 spec (pressures + avg-of-5): 89.0 % ± 3.3
- v2 planner + v1 estimator: 93.7 % ± 2.0
- v2 (pace planner + Bayesian): 95.6 % ± 1.6
