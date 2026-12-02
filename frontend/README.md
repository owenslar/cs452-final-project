# Four Degrees: frontend

React + Vite (TypeScript), Sigma.js + graphology for the graph view.
See `../plans/04-frontend.md`.

Needs the API running (`uv run python -m backend` from the repo root, port 8000).

```
npm install        # first time
npm run dev        # http://localhost:5173
npm test           # vitest (pure logic)
npm run build      # type-check + production build
npm run gen:api    # regenerate src/api-types.ts from the running API's /openapi.json
```
