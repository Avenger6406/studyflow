# Security

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting (Security tab, "Report a vulnerability") rather than a
public issue. I aim to reply within a week.

## Threat model

StudyFlow stores a student's study plan, study history, optionally an AI API key, and briefly handles
screenshots that can contain a name and student ID (exam schedules). The assets worth protecting are accounts,
those keys, and the operator's AI budget.

| Threat | Control | Where |
|---|---|---|
| Password guessing, credential stuffing | Argon2id hashes; per-email and per-IP rate limits; identical errors and timing for unknown emails | `security/passwords.py`, `api/auth.py` |
| Session theft | 256-bit random tokens, only their SHA-256 stored; HttpOnly, SameSite=Lax, Secure cookie; sliding expiry; password change signs out other sessions | `security/tokens.py`, `api/deps.py` |
| Cross-site request forgery | Every state-changing request needs a custom header a cross-site form cannot send, plus SameSite cookies | `main.py` |
| Cross-site scripting | React escapes output; `dangerouslySetInnerHTML` is banned by lint; strict Content-Security-Policy | `eslint.config.js`, `main.py` |
| One student reading another's data | Every query is scoped to the signed-in user; tested | `tests/api/test_auth_and_security.py` |
| Leaked AI keys | Users' keys encrypted at rest (HKDF-derived Fernet key), never returned, only the last 4 characters shown; operator key from the environment only; keys sent in a header, never in a URL | `security/tokens.py`, `ai/providers.py` |
| Burning the operator's AI budget | Monthly quota and hourly rate per account; every call metered with tokens and cost; pasted text and the catalog need no AI | `services/importer.py` |
| Server-side request forgery | Users cannot set an AI endpoint; providers are fixed by the operator | `schemas.py` (`AIKeyIn` forbids extra fields) |
| Prompt injection in an uploaded document | Document fenced as data; schema-constrained output; validation; human review before anything is saved; the draft can only touch the user's own semester | `ai/prompts.py`, `ai/schema.py` |
| Malicious images | Type checked by magic bytes; size, pixel and decompression-bomb limits; re-encoded to PNG, metadata stripped | `ai/images.py` |
| Personal data spreading | Exam schedules are flagged personal and never shared to the catalog; account deletion removes everything | `services/importer.py`, `api/auth.py` |
| Vulnerable dependencies and images | Dependabot; pip-audit and npm audit; Trivy gate on fixable high and critical issues; SBOM per build | `.github/` |
| Compromised CI supply chain | Third-party actions pinned to commit SHAs (after the March 2026 Trivy tag compromise, tags alone are not enough); least-privilege tokens; zizmor audits the workflows | `.github/workflows` |
| Container breakout | Non-root user, read-only root filesystem, all capabilities dropped, no privilege escalation, seccomp default | `Dockerfile`, `compose.yaml`, `deploy/k8s` |

## Configuration for production

- `STUDYFLOW_ENV=prod` refuses to start without an explicit `STUDYFLOW_SECRET_KEY` of at least 32 characters
  and with insecure cookies, and turns off the interactive API docs.
- Terminate TLS at the ingress and set `STUDYFLOW_TRUSTED_PROXIES` to the number of proxies in front, so rate
  limits see the real client address.
- Keep secrets in the platform's secret store (`kubectl create secret`, not files in the repository); the
  repository's history is scanned for secrets on every push.

## Known limits

- One replica on SQLite: fine for a school, not for a region. Moving to Postgres is a configuration change for
  SQLAlchemy and Alembic, but rate limits are kept in memory and would need Redis with more than one replica.
- No e-mail verification or password reset by e-mail yet.
