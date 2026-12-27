# ReVia Frontend

Web dispatch instrument for **ReVia (Intelligent Vehicle Routing and Optimization)** built with React, TypeScript (strict mode), and Vite.

## Visual Direction & Structure

The interface follows ReVia's dark Route Desk design system:

- **Palette:** `#0E1624` ground, `#162133` flat panels (`4px` radius, no shadows), `#2A3A55` structural rules, `#E6EDF7` primary text, `#93A4BF` secondary text, `#5B8CFF` cobalt (V1 & primary actions), `#3FD0D4` cyan (V2 & healthy status), `#F2B84B` amber (unserved deliveries & validation violations).
- **Typography:** `IBM Plex Sans` for interface & tables, `IBM Plex Sans Condensed` for stage titles, `IBM Plex Mono` for technical identifiers, with right-aligned `tabular-nums` figures.
- **Three integrated workflow stages:** `Plan`, `Optimize`, and `Analyze` (no unrelated SaaS sidebar or synthetic KPI rows).
- **Signature visualization:** `LoadLineDiagram` encodes leg distance as horizontal length and remaining cargo load on board as stroke thickness.

## Architecture

The frontend remains strictly decoupled from backend solver internals and communicates exclusively via HTTP JSON:

- `GET /health`
- `POST /api/v1/optimizations`

During local development, Vite proxies `/api` and `/health` to `http://127.0.0.1:8000` (configurable via `VITE_API_PROXY_TARGET`).

```text
src/
├── components/
│   ├── layout/         # AppShell, WorkspaceHeader
│   ├── ui/             # Button, DataTable, Icons, Panel, StatusIndicator
│   └── visualization/  # LoadLineDiagram
├── hooks/              # useBackendHealth
├── pages/              # PlanningPage, OptimizationPage, AnalysisPage
├── services/           # httpClient, reviaApi
├── styles/             # tokens.css, base.css, layout.css
├── types/              # api.ts, navigation.ts, optimization.ts
├── App.tsx
└── main.tsx
```

## Local Development & Quality Checks

```bash
npm install
npm run typecheck
npm run lint
npm run build
npm run dev
```
