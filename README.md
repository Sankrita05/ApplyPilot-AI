# ApplyPilot AI

ApplyPilot AI is a staged job research and application preparation platform. It keeps candidate facts verifiable, links generated documents to their source resume and job, and requires fresh explicit approval before each submission.

## Quick start

Requirements: Docker Compose. Copy `.env.example` to `.env`, set a strong `APP_SECRET_KEY`, then run:

```sh
docker compose up --build
```

API docs: http://localhost:8000/docs. Web: http://localhost:3000. The first phase currently provides the API foundation; product workflows are delivered in the phases described in [ARCHITECTURE.md](ARCHITECTURE.md). Optional AI and job-provider credentials are not needed for manual profile/resume setup.

## Safety and data

Never use this service to bypass CAPTCHA, MFA, bot checks, access controls, or platform terms. Browser preparation stops at unsupported or ambiguous steps. Application submission is gated per application by a fresh approval bound to an unchanged preview. Use private storage and HTTPS in deployments. Uploaded documents and profile data are sensitive personal information; restrict access and configure backups/deletion policies.

See [ARCHITECTURE.md](ARCHITECTURE.md) for module boundaries, schema, API contracts, dependencies, and delivery phases.
