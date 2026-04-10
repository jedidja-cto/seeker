# Contributing

## Commit Convention

This repository uses Conventional Commits for a readable history and automated release workflows.

Supported prefixes:

- `feat:` for new features
- `fix:` for bug fixes
- `chore:` for maintenance and tooling work
- `docs:` for documentation changes

Examples:

- `feat: add apify job ingestion service`
- `fix: handle missing persona template defaults`
- `chore: align firebase hosting targets`
- `docs: add onboarding runbook`

## Branching Strategy

This repository follows a lightweight GitFlow model:

- `main` contains production-ready releases.
- `develop` is the default integration branch.
- `feature/*` branches are created from `develop` for new work.
- `release/*` branches are cut from `develop` for stabilization.
- `hotfix/*` branches are created from `main` for urgent production fixes.

## Pull Request Expectations

- Keep pull requests focused and reviewable.
- Reference architecture decisions when introducing major design changes.
- Include tests or validation notes for backend and frontend behavior changes.
- Update `CHANGELOG.md` for user-visible or operationally significant changes.

## Environment and Secrets

- Never commit secrets to source control.
- Store local secrets in `.env`.
- Keep shared non-secret defaults in `config.yaml`.
- Review tenant isolation impacts whenever schema or query behavior changes.
