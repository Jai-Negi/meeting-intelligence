# Contributing

## Local setup

You need Python 3.11 and Node 22 or newer, or Docker (see the README).

1. In `backend/`, copy `.env.example` to `.env` and fill in the keys you actually use. Never commit the real `.env`.
2. Backend: from `backend/`, create a virtual environment with `python3.11 -m venv venv`, install `requirements-dev.txt` into it, and run `venv/bin/python -m pytest tests/ -v`.
3. Frontend: from `frontend/`, run `npm ci` then `npm run dev`.

## Pull requests

Keep changes small and focused. Match the existing commit style (`feat:`, `fix:`, `test:`, `docs:`). Include tests when you change backend or frontend behaviour, and make sure a new test fails without your change. Never commit secrets, local databases or test reports.

## Checks before a pull request

Run these locally first. CI runs the same checks on every pull request.

- Backend: `venv/bin/python -m pytest tests/` from `backend/`.
- Frontend: from `frontend/`, run `npm test` (Vitest), `npx tsc --noEmit`, `npm run lint` and `npm run build`.
