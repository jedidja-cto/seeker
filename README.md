# seeker-com

Career automation and labor market intelligence platform combining Firebase-hosted frontend experiences with Python backend services for scraping, enrichment, and tailored career guidance.

## Overview

`seeker-com` is organized as a monorepo with:

- `firebase/` for the Firebase frontend project.
- `backend/` for Python services, APIs, and shared runtime logic.
- `docs/` for ADRs and operating guides.

The backend is designed around YAML-driven configuration, structured logging, explicit failure boundaries, and multi-user data isolation that is ready for Supabase Row Level Security policies.

## System Flow

```mermaid
flowchart LR
    A["User Onboarding (Firebase)"] --> B["Persona YAML (Supabase)"]
    B --> C["Scraper (Apify)"]
    C --> D["Tailoring (Gemini)"]
    D --> E["Review (UI)"]
```

## Architecture Highlights

- Firebase handles authentication and static hosting for the frontend surface.
- FastAPI exposes backend workflows to the frontend.
- Apify-powered scrapers collect job leads and labor market signals.
- Gemini 1.5 Flash powers tailoring and summarization workflows.
- Supabase Postgres stores user profiles, leads, and market insights, with tables structured for tenant-aware access control.
- Shared YAML persona definitions provide repeatable search and tailoring behavior.

## Repository Layout

```text
.
|-- firebase/
|-- backend/
|   |-- api/
|   |-- config/
|   |-- core/
|   |   |-- llm/
|   |   |-- pdf/
|   |   `-- scrapers/
|   |-- shared/
|   `-- schema.sql
|-- docs/
|   `-- adr/
|-- CHANGELOG.md
|-- CONTRIBUTING.md
|-- firebase.json
`-- pyproject.toml
```

## Getting Started

1. Create a Python 3.12+ virtual environment.
2. Install backend dependencies from `pyproject.toml`.
3. Add runtime secrets to `.env`.
4. Create or update `config.yaml` to match your deployment environment.
5. Apply `backend/schema.sql` to your Supabase Postgres instance.
6. Configure Firebase Hosting for the `firebase/` application.

## Production Notes

- Backend logs should be emitted as structured JSON for ingestion by observability tooling.
- All data access should include a `user_id` or equivalent tenant context before enabling RLS policies.
- Persona definitions in YAML are intended to be versioned and promotable across environments.
