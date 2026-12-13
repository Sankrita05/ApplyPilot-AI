# ApplyPilot AI — Architecture and Delivery Plan

## Product boundary

ApplyPilot is a single-user-facing job research and application workspace. Its workflow is deliberately staged: source job data → extract requirements → assess eligibility and fit → create job-linked documents → prepare supported forms → show a reviewable approval package → submit only after a fresh, explicit approval for that application → record verifiable evidence and status. No candidate facts are invented, and external page content is untrusted data.

Initial integrations will prefer public/official APIs and permitted job-board feeds. Manual URL/text import is the fallback. LinkedIn and other sites are not scraped absent an authorised integration. Playwright adapters stop on CAPTCHA, MFA, access controls, ambiguous questions, or unsupported forms and preserve the session for human handling.

## Module boundaries

| Module | Responsibility | Boundary |
|---|---|---|
| `identity` | Users, password hashing, session/token issuance | Never persist plaintext passwords or provider secrets |
| `profile` | Verified candidate facts and preferences | Facts carry verification state/source; generated text cannot add facts |
| `documents` | Resume ingestion, parsing, immutable versions, tailored artifacts | Master resume is immutable; every derivative points to source resume + job |
| `jobs` | Searches, authorised source adapters, manual import, deduplication | Source adapters own rate limits/terms; canonical job record is source-agnostic |
| `intelligence` | JD extraction, matching, eligibility, explainability | Deterministic requirement checks gate semantic score |
| `generation` | Tailored resumes, cover letters, answers | Structured output, provenance, factual validation, human editable |
| `automation` | Browser contexts, ATS adapters, form mapping and validation | Adapter interface; no bypass; stop on uncertain or blocked state |
| `approvals` | Immutable preview snapshot and explicit approval | Approval is single-application, fresh, bound to snapshot hash |
| `tracking` | Application lifecycle/events/evidence | Submission status only advances with recorded evidence or user action |
| `analytics` | Aggregates and skill-gap summaries | Derived only from persisted records; no fabricated metrics |
| `notifications` | In-app events/reminders | Email is optional and separately configured |

## Repository structure

```text
apps/web/                 Next.js App Router frontend
  src/app/                pages and layouts
  src/components/         shared UI
  src/lib/                API client and client state
services/api/             FastAPI application
  app/api/v1/              versioned routers
  app/core/                settings, security, logging
  app/db/                  SQLAlchemy base/session
  app/models/              persistence models
  app/schemas/             Pydantic request/response contracts
  app/modules/             domain services and adapters
  alembic/                 migrations
  tests/                   API/domain tests
packages/contracts/        OpenAPI-derived TS contracts (later generated)
infra/                     compose and deployment assets
docs/                      operational/security documentation
```

## Database schema (PostgreSQL)

All identifiers are UUID; mutable records have `created_at`/`updated_at` UTC timestamps. User-owned rows have `user_id` and cascade on account deletion unless audit retention rules require anonymisation.

| Table | Key fields and constraints |
|---|---|
| `users` | email unique (case-folded), password_hash, is_active, created_at |
| `candidate_profiles` | user_id unique FK, verified contact/location/preferences JSONB, profile_version |
| `resumes` | user_id, original storage key, media type, checksum, parse status; unique(user_id, checksum) |
| `resume_versions` | resume_id, version, parsed_data JSONB, source, verified_at; unique(resume_id, version) |
| `candidate_skills` | user_id, normalized_name, proficiency/source/verified; unique(user_id, normalized_name) |
| `candidate_projects` | user_id, title, description, skills JSONB, evidence/source, verified |
| `job_search_preferences` | user_id, query terms, locations, work modes, filters, weights JSONB |
| `job_sources` | kind, configuration reference, enabled; secrets stored in secret manager |
| `jobs` | source_id, external_id nullable, canonical company/title/location/url, description, posted_at, open/last-seen state; unique(source_id, external_id) when external id exists; partial manual dedupe index |
| `job_descriptions` | job_id unique, structured_data JSONB, raw_text, parser_version |
| `job_skills` | job_id, normalized_name, requirement_type; unique(job_id, normalized_name, requirement_type) |
| `job_match_scores` | user_id, job_id, score 0–100, components JSONB, warnings JSONB, algorithm_version; unique(user_id, job_id, algorithm_version) |
| `tailored_resumes` | user_id, job_id, source_resume_version_id, artifact keys (PDF/DOCX/LaTeX), comparison JSONB, content hash |
| `cover_letters` | user_id, job_id, source profile/resume version, content, tone, provenance JSONB |
| `application_answers` | user_id, job_id, application_id nullable FK, question, answer, source facts JSONB, verified_by_user_at |
| `applications` | user_id, job_id, status, tailored_resume_id, cover_letter_id, submitted_at, candidate-reported submission evidence; unique(user_id, job_id) by default |
| `application_events` | application_id, actor, event_type, from/to status, details JSONB, created_at |
| `browser_sessions` | application_id unique, ATS origin, encrypted Playwright storage state, expiry; no raw auth state in DB |
| `automation_tasks` | application_id, state, retry_count, checkpoint JSONB, error_code, timestamps |
| `approval_requests` | application_id, snapshot_hash, immutable snapshot JSONB, requested_at, expires_at, approved_at, consumed_at, invalidated_at |
| `notifications` | user_id, kind, title, message, payload JSONB, read_at, created_at |
| `audit_logs` | user_id nullable, actor, action, target, redacted details JSONB, created_at |

File bytes live in private object storage/local development storage, never public paths. Browser state is encrypted at rest and isolated by user. Secrets are injected from environment/secret manager and never placed in source or database plaintext.

## API contracts (initial `/api/v1`)

| Method/path | Contract / behavior |
|---|---|
| `POST /auth/register` | `{email,password}` → user/session; generic duplicate-email error |
| `POST /auth/login` | `{email,password}` → access token (short-lived); refresh/session strategy configurable |
| `GET/PATCH /profile` | Read/update verified profile and preferences; explicit field-level verification |
| `POST /resumes` | multipart PDF/DOCX/TXT → resume id + parse status |
| `GET /resumes/{id}` | Metadata, parsed extraction, verification flags; owner scoped |
| `POST /jobs/import` | `{url?,description?,company?,title?}` → canonical job; manual import allowed |
| `POST /job-sources` | `{provider,board_token,display_name,region}` → connect an owned Greenhouse or Lever public board |
| `GET /job-sources` / `POST /job-sources/{id}/sync` | List connected boards; fetch published postings and upsert/deduplicate canonical jobs |
| `GET /jobs` | Filters, paging, saved/discovered state and match summary |
| `GET /jobs/{id}` | Structured description, matched/missing skills, eligibility reasons |
| `POST /jobs/{id}/match` | Recompute match from current verified profile and configured weights |
| `PATCH /profile/skills` | `{skills:[...]}` → save user-entered skill statements; returned as unverified user input |
| `POST /jobs/{id}/documents` | `{resume_id,tone}` → tailored resume + cover letter task/result |
| `GET /jobs/{id}/documents` | List job-linked resume and cover letter versions, provenance, and comparison reports |
| `GET /documents/resumes/{id}/{format}` | Owner-scoped DOCX, PDF, or LaTeX download |
| `POST /jobs/{id}/answers` | `{questions?}` → persisted answer drafts; unsupported or unknown personal questions are left blank and flagged |
| `PATCH /answers/{id}` | `{answer,verified}` → edit an owned draft and record candidate verification time |
| `POST /applications` | `{job_id,mode}` → idempotent application record; no submission |
| `POST /applications/{id}/prepare` | Populate supported form and save answers; stops at review boundary |
| `GET /applications/{id}/preview` | Complete snapshot, documents, answers, validation and warnings |
| `POST /applications/{id}/approval` | `{snapshot_hash,confirm:true}` → approval record; fresh and hash-bound |
| `GET /applications/{id}/events` | Application activity timeline, owner-scoped |
| `GET /applications` / `PATCH /applications/{id}` | Track/list; status changes are evented; marking submitted requires a current approval and candidate-reported confirmation evidence |
| `GET /notifications` / `PATCH /notifications/{id}` | List owner-scoped in-app notifications and mark read |
| `GET /analytics/summary` | Date-filtered counts, funnel, conversion, skill gaps |

All errors use `{error:{code,message,request_id,details?}}`; list endpoints use `{items,next_cursor}`. Writes are owner-scoped, validated, rate-limited, and audited. OpenAPI is the source of generated frontend types.

## Matching model

Default weighted score: skills 30%, experience 20%, project relevance 15%, education 10%, responsibilities 10%, keyword coverage 10%, preferences 5%. Each component and evidence terms are persisted. Mandatory qualifications are evaluated separately and can mark `ineligible` regardless of semantic similarity; missing mandatory requirements and work-authorisation/location blockers are surfaced. Weights are normalised after user edits, and algorithm version is recorded. An unavailable embedding service degrades to explicit matching and marks that component unavailable; it does not fabricate a score.

## External dependencies

PostgreSQL + pgvector (optional at first), Redis + Celery, private object storage, OpenAI-compatible model API (optional; local deterministic paths remain), Playwright browser workers, PyMuPDF/python-docx, httpx, Next.js/TypeScript/Tailwind, Docker Compose. The current discovery adapters call Greenhouse's public jobs endpoint with descriptions and Lever's public published postings endpoint. Greenhouse documents possible rate limits, so sync is user-triggered and locally throttled. Ashby documents a public postings feed for building an organization's own careers page, while its integration guidance says it does not support tools that aggregate postings from that feed; ApplyPilot therefore does not use it for cross-company discovery without a dedicated partner or other explicit authorization. The authenticated Ashby `jobPosting.list` API also requires a customer credential with `jobsRead` and can include unlisted roles unless `listedOnly` is set. See the [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html), [Lever Postings API](https://github.com/lever/postings-api/blob/master/README.md), [Ashby Public Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api), [Ashby integration guidance](https://developers.ashbyhq.com/docs/integration-partners), and [Ashby jobPosting.list reference](https://developers.ashbyhq.com/reference/jobpostinglist).

## Phased implementation

1. **Foundation (implemented initial slice):** monorepo skeleton, settings, SQLAlchemy models/migration baseline, auth, editable profile, resume upload/text extraction, Docker, environment template, docs, first dashboard route.
2. **Intelligence (in progress):** manual job import and owner-scoped deduplication, deterministic job skill/experience extraction, literal overlap matching, eligibility review warnings, persisted explanations, initial import/match UI and tests. Remaining: structured resume parse review, richer requirement extraction, configurable weights, semantic retrieval.
3. **Generation (initial slice implemented):** job-linked resume drafts, provenance-aware cover letters and answers, DOCX/PDF/LaTeX artifacts, and comparison reports. Resume wording stays unchanged; recognized sections may be reordered using literal job keyword overlap. Remaining: verified structured resume facts, richer factual validation, answer editing/verification, cover-letter file export, and LLM-backed rewriting.
4. **Discovery (in progress):** manual import, owner-scoped source registry, published Greenhouse and Lever adapters, bounded fetches, external-ID deduplication, manual-import reconciliation, local search filters, and closed/last-seen tracking after complete syncs. Remaining: configurable preferences, background scheduling/retries, other official sources, and Ashby through a dedicated partner or explicit authorization.
5. **Automation (initial prepare-only slice implemented):** supported HTTPS ATS host guard (Greenhouse, Lever, Ashby, Workday), verified identity field mapping, tailored resume upload, required-field checks, screenshots, encrypted browser state, and persisted task checkpoints. It stops for unsupported redirects, verification gates, required unknown fields, and unsupported controls. Remaining: background worker, richer ATS-specific adapters, candidate-provided answer mapping, and a supported final-form submission runner.
6. **Approval and tracking (initial slice implemented):** immutable hash-bound preview, explicit per-application approval with a 15-minute expiry, owner-scoped tracker and event history, in-app notifications, duplicate prevention, and submission status only after current approval plus candidate-reported confirmation evidence. This release does not click the employer's final submit control; external submission remains a candidate action and is labeled accordingly.
7. **Analytics and production readiness:** charts, audit/security review, rate limiting, CI, monitoring, backups, deployment and end-to-end verification.

Each phase ships only verified behavior. Provider-dependent functions report “not configured” rather than returning dummy data. Tests are added for domain rules, API ownership, migrations, generation provenance, automation stop conditions, approval freshness and status transitions.
