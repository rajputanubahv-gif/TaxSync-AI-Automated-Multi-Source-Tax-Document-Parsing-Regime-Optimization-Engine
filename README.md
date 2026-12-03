# TaxSync AI - frontend (React + Vite + Tailwind)

Needs Node.js 20 or newer (`node --version`).

```powershell
cd C:\TaxSync-AI\frontend
npm install          # first time only
npm run dev          # http://localhost:5173
```

The backend must be running in another terminal (`cd C:\TaxSync-AI\backend; .\.venv\Scripts\Activate.ps1; python app.py`).
Vite forwards every `/api/...` call to http://127.0.0.1:5000, so no CORS setup is needed.

Pages (`src/pages/`):

| Page | What it does |
|---|---|
| `Overview.jsx` | dashboard: KPIs, recommended regime, plain-language insights, income mix |
| `Documents.jsx` | upload with live progress (SSE), age band |
| `Review.jsx` | document viewer with AI boxes next to the fields (`components/DocViewer.jsx`), deductions |
| `Compare.jsx` | old vs new, insights, waterfall, PDF report |
| `WhatIf.jsx` | sliders for salary / HRA / 80C / 80D / NPS / 80E, live break-even and tax curve |
| `History.jsx` | earlier calculations (last 24 hours), open or delete |

- English / हिंदी: globe button top right (texts live in `src/i18n.jsx`).
- Light / dark: moon / sun button. Look: navy sidebar, ink-blue actions, IBM Plex Sans (+ Devanagari), totals with the accounting double rule; colours live as tokens at the top of `src/index.css`.
- `Ctrl + K`: command palette (jump to a page, switch theme or language, download the report).
- Viewer: point at a field to see where it was read on the page; click a box to jump to its field.
