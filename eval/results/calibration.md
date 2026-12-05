# Experiment 1: pace calibration

2000 simulated students per scenario, 20 sessions each. Cells show the typical estimation error (geometric mean of |estimate / truth - 1|) after *k* sessions of the course. Lower is better.

### clean

| estimator | k=0 | k=1 | k=3 | k=5 | k=10 | k=20 |
|---|---:|---:|---:|---:|---:|---:|
| v1 spec rule (avg of 5 + threshold) | 36.5 % | 31.7 % | 25.8 % | 23.9 % | 23.6 % | 23.3 % |
| moving average of 5 | 36.5 % | 26.7 % | 15.0 % | 11.9 % | 11.6 % | 11.4 % |
| v2 Bayesian (robust, hierarchical, forgetting) | 36.5 % | 21.3 % | 13.6 % | 10.9 % | 7.8 % | 6.0 % |
| ablation: no outlier handling | 36.5 % | 21.3 % | 13.5 % | 10.8 % | 7.7 % | 6.0 % |
| ablation: no hierarchy (prior = 1.0) | 36.5 % | 22.0 % | 14.2 % | 11.4 % | 8.3 % | 6.4 % |
| ablation: no forgetting | 36.5 % | 21.3 % | 13.6 % | 10.8 % | 7.6 % | 5.5 % |

### outliers (5 % forgotten timers)

| estimator | k=0 | k=1 | k=3 | k=5 | k=10 | k=20 |
|---|---:|---:|---:|---:|---:|---:|
| v1 spec rule (avg of 5 + threshold) | 36.3 % | 42.1 % | 43.4 % | 43.0 % | 44.7 % | 43.9 % |
| moving average of 5 | 36.3 % | 37.7 % | 32.6 % | 31.7 % | 31.8 % | 31.3 % |
| v2 Bayesian (robust, hierarchical, forgetting) | 36.3 % | 26.6 % | 16.7 % | 12.7 % | 9.6 % | 7.6 % |
| ablation: no outlier handling | 36.3 % | 26.6 % | 19.0 % | 15.7 % | 12.5 % | 10.4 % |
| ablation: no hierarchy (prior = 1.0) | 36.3 % | 24.6 % | 16.5 % | 12.9 % | 9.9 % | 7.8 % |
| ablation: no forgetting | 36.3 % | 26.6 % | 16.6 % | 12.7 % | 9.4 % | 6.9 % |

### drift (30 % faster by the end)

| estimator | k=0 | k=1 | k=3 | k=5 | k=10 | k=20 |
|---|---:|---:|---:|---:|---:|---:|
| v1 spec rule (avg of 5 + threshold) | 36.5 % | 31.7 % | 28.0 % | 28.5 % | 34.2 % | 53.0 % |
| moving average of 5 | 36.5 % | 26.7 % | 15.4 % | 13.0 % | 12.8 % | 13.0 % |
| v2 Bayesian (robust, hierarchical, forgetting) | 36.5 % | 21.3 % | 13.7 % | 11.3 % | 10.0 % | 15.7 % |
| ablation: no outlier handling | 36.5 % | 21.3 % | 13.6 % | 11.2 % | 10.0 % | 15.8 % |
| ablation: no hierarchy (prior = 1.0) | 36.5 % | 22.0 % | 14.3 % | 11.9 % | 10.8 % | 17.2 % |
| ablation: no forgetting | 36.5 % | 21.3 % | 13.7 % | 11.3 % | 10.5 % | 21.1 % |

### cold start (3 other courses known)

| estimator | k=0 | k=1 | k=3 | k=5 | k=10 | k=20 |
|---|---:|---:|---:|---:|---:|---:|
| v1 spec rule (avg of 5 + threshold) | 36.4 % | 31.9 % | 26.4 % | 24.3 % | 23.8 % | 23.9 % |
| moving average of 5 | 36.4 % | 26.7 % | 15.4 % | 11.9 % | 11.6 % | 11.6 % |
| v2 Bayesian (robust, hierarchical, forgetting) | 32.5 % | 21.1 % | 13.6 % | 10.8 % | 8.0 % | 6.2 % |
| ablation: no outlier handling | 32.5 % | 21.0 % | 13.5 % | 10.7 % | 7.9 % | 6.1 % |
| ablation: no hierarchy (prior = 1.0) | 36.4 % | 22.5 % | 14.3 % | 11.3 % | 8.3 % | 6.3 % |
| ablation: no forgetting | 32.5 % | 21.1 % | 13.5 % | 10.7 % | 7.7 % | 5.5 % |
