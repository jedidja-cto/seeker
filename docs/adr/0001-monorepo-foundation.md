# ADR 0001: Monorepo Foundation

## Status

Accepted

## Context

The platform combines a Firebase frontend, Python APIs, scraper workflows, and shared configuration assets. These pieces need coordinated versioning and operational guidance.

## Decision

Adopt a monorepo that separates frontend and backend concerns while preserving shared configuration and documentation at the repository root.

## Consequences

- Shared personas and configuration can evolve with application code.
- Deployment boundaries remain clear between Firebase and Python services.
- Teams can add CI, migrations, and environment-specific overlays without restructuring the repository.
