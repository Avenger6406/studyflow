# AI in StudyFlow, and what it costs

The first version of StudyFlow avoided AI on purpose: a reviewer would ask who pays for the tokens. Version 2
answers that question with the architecture rather than by avoiding AI.

## Where AI is used, and where it is not

| Job | How | AI calls |
|---|---|---|
| Today's plan, pace estimates, semester forecast | Deterministic code in `backend/src/studyflow/domain` | None, ever |
| Adding a course someone already imported | Shared catalog lookup | None |
| Reading pasted syllabus text | Rule-based parser (`ai/rule_based.py`) | None |
| Reading a syllabus or exam-schedule **screenshot** | Vision model with a JSON schema | One per import |

So the only cost is one model call when a student imports a screenshot, and most students never need to: the
first student in a course imports its syllabus, checks it, and shares the structure; everyone after them adds
the course from the catalog for free. The exam schedule is personal (it carries a name and student ID), so it
is never shared, but it is one import per semester.

## Who pays

Resolved in this order for every import (`services/importer.py`, `resolve_provider`):

1. **The student's own key**, if they saved one in Settings. Gemini keys from Google AI Studio have a free
   tier, so for most students this is free. Keys are encrypted at rest (HKDF-derived Fernet key) and only the
   last four characters are ever shown again.
2. **The server's key**, limited per account per calendar month (`STUDYFLOW_IMPORT_MONTHLY_QUOTA`, default
   15) and per hour. Every call is logged in `ai_usage` with tokens and estimated cost.
3. **A local model** through any OpenAI-compatible server, such as Ollama with `qwen2.5vl:7b`. Zero cost per
   call; the operator pays for the machine.
4. **Replay** of recorded answers (demo and CI), and the **rule-based parser** for pasted text: free.

Students cannot point the server at their own AI endpoint: an arbitrary URL would let anyone make the server
send requests into its own network (server-side request forgery).

## What an import costs

Estimate for one screenshot on Gemini Flash at the standard list price of $1.50 per million input tokens and
$7.50 per million output tokens (prices in `ai/pricing.py`, overridable with `STUDYFLOW_PRICES_JSON`):

| | Tokens | Cost |
|---|---:|---:|
| Instructions and JSON schema | ~1,500 | |
| One screenshot (high resolution) | ~1,100 | |
| **Input** | **~2,600** | **$0.0039** |
| Extracted JSON for a 10-chapter syllabus | ~700 | |
| Thinking, at the "low" level StudyFlow requests | ~800 | |
| **Output** | **~1,500** | **$0.0113** |
| **Total per import** | | **about 1.5 US cents** |

These are estimates; the benchmark below measures the real numbers, and every live import shows its actual
tokens and cost to the student on the review screen. Thinking tokens are billed as output, which is why the
Gemini provider asks for a low thinking level: reading a table off a screenshot needs little reasoning.

What that means for an operator paying for everything on their own key:

- Worst case, a student uses the whole quota: 15 × $0.015 ≈ **$0.23 per student per month**.
- Typical case: one exam schedule per semester and the occasional syllabus not yet in the catalog, about
  **5 cents per student per semester**.
- The catalog makes the cost per course roughly constant: a course with 300 students costs one import.

## Prompt injection and bad output

A screenshot or pasted page is untrusted input that the model reads, so:

- The page is wrapped as data, and the system prompt says to ignore any instructions inside it.
- The model can only answer through a JSON schema (structured output), so it cannot "reply" with anything else.
- The answer is validated with Pydantic: course codes are normalised (`prp201C` → `PRP201c`), dates must be
  real dates inside the semester, weights must be numbers, unknown assessment kinds become `other`.
- Nothing is saved until the student has reviewed and edited the draft, and the draft cannot do anything but
  create courses, chapters and dates in that student's own semester.
- Images are re-encoded before they leave the server: format checked by magic bytes, size and pixel limits
  against decompression bombs, EXIF metadata (location, device) stripped.
- Exam schedules are flagged as personal data and are never shared to the catalog.

## The import benchmark

`eval/import_eval` holds a public benchmark of 42 synthetic documents: 12 course pages as light and dark
screenshots and as pasted text, and 6 exam schedules with made-up names. Ground truth is in JSON next to each.
Real screenshots from FPT's portals are copyrighted course material or personal data, so they stay out of the
repository; the scorer reads a private folder with the same format when you have one.

```bash
cd backend
uv run python ../eval/import_eval/score.py rules                     # pasted text, no AI: 100 % on this set
STUDYFLOW_GEMINI_API_KEY=... uv run python ../eval/import_eval/score.py gemini --record --pause 4
uv run python ../eval/import_eval/score.py openai --model qwen2.5vl:7b # local Ollama
uv run python ../eval/import_eval/score.py replay                    # recorded answers, no tokens (CI)
```

The rule-based score is optimistic: the parser was written for this exact page format. The model scores are
what matter, and they come with measured latency, tokens and cost per document. `--record` saves the live
answers so CI and the demo can replay them without spending tokens.
