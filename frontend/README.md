# Meeting Intelligence: frontend

The Next.js app for Meeting Intelligence: a landing site that explains the product, and the app where people upload a recording, watch it being processed, and read the action items, decisions, timeline, summary, guardrail flags and follow-up email. The backend lives in `../backend`; see the [main README](../README.md) for the whole project.

## Requirements

- Node 22 or newer
- The backend API running (by default on http://localhost:8000)

## Commands

Run these from `frontend/`.

| Command | What it does |
|---|---|
| `npm ci` | Installs the exact dependencies in `package-lock.json` |
| `npm run dev` | Starts the dev server on http://localhost:3000 |
| `npm test` | Runs the Vitest unit tests once |
| `npx next typegen && npx tsc --noEmit` | Type check |
| `npx eslint app/` | Lint |
| `npm run build` | Production build |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Where the API is. A trailing slash is ignored, and a blank value means the default. It is read at build time |

## Routes

| Route | What it is |
|---|---|
| `/` | The landing site |
| `/app` | Upload a recording and see past meetings |
| `/app/meetings/[id]` | One meeting: progress while it is processing, then the results |
| `/app/sample` | A finished sample meeting, with no backend needed |

## Layout

| Folder | What is in it |
|---|---|
| `app/(site)/` | The landing site, including the scroll story in `story/` |
| `app/app/` | The app's routes and `app.css` |
| `app/_components/` | Components, grouped by area: `upload`, `library`, `meeting`, `email`, `site` and shared `ui` |
| `app/_lib/` | Helpers with no UI: the API client, parsing the server's answers, polling, formatting. Unit tests sit next to the file they test, as `*.test.ts` |
| `app/globals.css` | Colour tokens, markers and the reduced-motion rules |

## Design notes

- Colours come from the tokens in `app/globals.css`. Every token pair used for text meets WCAG 2.2 AA contrast.
- Two typefaces: Literata for words people said (transcripts and quotes), Schibsted Grotesk for words the app wrote. Both are fetched at build time and served from this site.
- Motion respects `prefers-reduced-motion`: with it on, everything is shown in its final state.
- Markers never rely on colour alone: action items and decisions also carry an icon, and forced-colours mode uses different underline styles.
