# Plan 04: React frontend (Dec 1–3)

**Goal:** the app from the design doc's UX sketch. Pick 1–4 films you love,
turn the niche dial, and get explained recommendations with posters, plus an
interactive graph showing the people who connect them. The core app (no graph)
is demo-able first; the graph view comes second.

**Builds on:** plan 03's API (`uv run python -m backend` on 127.0.0.1:8000),
already CORS-enabled for `localhost:5173`.

**Out of scope:** Letterboxd username import, the hop-count slider, the
whole-graph "galaxy map", Louvain clusters (all stretch goals in the design
doc), deployment.

**Stack** (from the design doc): React + Vite (TypeScript), Sigma.js +
graphology for the graph. Node 25 / npm 11 are already installed.

---

## Choices (defaults, easy to change)

| Choice | Default | Why |
| :--- | :--- | :--- |
| Language | **TypeScript** | API response types are generated from FastAPI's `/openapi.json`, so a renamed field shows up as an error in the editor, not a blank screen |
| Styling | **One plain CSS file** with CSS variables | No extra framework to learn. Dark, poster-forward look in an **original** style (no Letterboxd branding) |
| Data fetching | Plain `fetch` in a small `api.ts` | Five endpoints don't need a library |
| Graph | `sigma` + `graphology` + `@react-sigma/core` | `@react-sigma` wraps Sigma as React components. ForceAtlas2 layout from `graphology-layout-forceatlas2` |
| API URL | Call `http://127.0.0.1:8000` directly | CORS is already set up for this (plan 03). Configurable with `VITE_API_URL` |
| Tests | `vitest` for pure logic, then a manual demo run | The logic worth testing (graph building, explanation text) is plain functions |

### React in one paragraph (for reading the code)
- A **component** is a function that returns what to draw (JSX, HTML-like
  syntax).
- **State** (`useState`) is data that redraws the component when it changes:
  the chosen seeds, the dial value, the results.
- An **effect** (`useEffect`) runs side work after drawing, like "when seeds
  or alpha change, call `/recommend`."
- Data flows down through **props**; events flow up through callbacks
  (`onAddSeed(film)`).

That's nearly everything this app uses.

---

## Phase 0: Scaffold (~30 min) ✅

```
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install graphology sigma @react-sigma/core graphology-layout-forceatlas2
npm install -D vitest openapi-typescript
```
```
frontend/
  src/
    api.ts            # fetch wrappers: health, meta, search, recommend, neighborhood
    api-types.ts      # GENERATED from /openapi.json (npm run gen:api), never edited by hand
    App.tsx           # page layout + top-level state (seeds, alpha, results)
    components/
      SeedPicker.tsx  # search box + dropdown + seed chips
      NicheDial.tsx   # slider
      Results.tsx     # recommendation cards
      GraphView.tsx   # Sigma graph (Phase 3)
      StatusBanner.tsx
    graph.ts          # pure: API neighborhood -> graphology Graph (+ layout)
    explain.ts        # pure: result -> "3 who love Stalker, 1 who loves Heat"
    styles.css
  public/tmdb-logo.svg
```
- `package.json` script: `"gen:api": "openapi-typescript http://127.0.0.1:8000/openapi.json -o src/api-types.ts"`.
  Rerun it whenever the API's shapes change.
- Add `frontend/node_modules/` and `frontend/dist/` to `.gitignore`.
- Run: `npm run dev` → `http://localhost:5173`. Vite binds to localhost by
  default.

**Check:** the Vite starter page loads, and `npm run gen:api` writes types
while the API is running.

**Done (Dec 1):**
- Vite 8 + React 19 + TypeScript 7 template, renamed `four-degrees-frontend`.
- Installed: `graphology` 0.26, `sigma` 4.0, `@react-sigma/core` 6.0,
  `graphology-layout-forceatlas2` 0.10. Dev: `vitest` 4.1,
  `graphology-types`.
- **Changed:** `openapi-typescript` isn't a project dependency. It needs
  TypeScript 5's JavaScript API, and TypeScript 7 (the new Go-based compiler
  the template ships) doesn't have one. `npm run gen:api` runs it via
  `npx -y openapi-typescript@7.13.0` with its own TS 5. `src/api-types.ts`
  is generated (822 lines). It only needs the API running, not Neo4j.
- `vite.config.ts`: `localhost:5173` with `strictPort`, because the API's
  CORS only allows that port. Vitest runs in node mode.
- The template's demo page, CSS and assets are replaced by a minimal `App`,
  `styles.css` (color variables) and a short README. `node_modules/` and
  `dist/` are ignored by the template's `frontend/.gitignore`.
- Checked: `npm run build` (219 KB JS, 69 KB gzipped), `npm test`,
  `npm run lint`, and `npm run dev` serving "Four Degrees" on localhost only.

## Phase 1: API client + app shell (~45 min) ✅

1. `api.ts`: one typed function per endpoint, using the generated types.
   - Non-2xx responses become an `ApiError` carrying the API's `detail`
     message.
   - 422 detail lists are turned into one readable line.
2. `App.tsx`:
   - On load, fetch `/meta` (for the default α, limits and attribution) and
     `/health`.
   - Layout from the UX sketch: header, controls row, then results (and later
     the graph) side by side.
3. `StatusBanner`: if `/health` fails, show "Can't reach the database. Start
   Docker, then `docker compose start`" or "API not running: `uv run python
   -m backend`". Recheck every few seconds until it's OK.
4. **TMDB attribution in the footer:** the required notice from `/meta`
   plus TMDB's logo (from their brand assets, stored in `public/`). This
   satisfies the item carried over from plan 01.

**Check:** with the API stopped, the banner explains what to start. Start it,
and the banner disappears by itself.

**Done (Dec 1):**
- `src/api.ts`:
  - typed `api.health / meta / search / film / recommend / neighborhood`
  - `ApiError` (status 0 = API unreachable)
  - `formatDetail` turns 422 lists into one line
  - `posterUrl`
- `npm run gen:api` now passes `--default-non-nullable false`. Without it,
  request fields that have defaults (`alpha`, `limit`, …) were generated as
  required. Found by the build.
- `src/useHealth.ts` polls `/health` every 3 s while something is down and
  every 30 s while OK. States: api-down / db-down / error / ok.
  `StatusBanner` shows the exact command to run.
- `App.tsx` shell: header (with the graph's film count), banner, controls
  panel, results + graph panels, and a footer with **TMDB's official logo**
  (`public/tmdb-logo.svg`, downloaded unchanged from TMDB's attribution page)
  and the notice from `/meta`. Closes the attribution item from plan 01.
- `src/api.test.ts`: 7 vitest tests. Build, lint and tests pass. The dev
  page, logo, and CORS from `http://localhost:5173` were checked with curl. A
  visual check in the browser is still needed (by you).

## Phase 2: Core app without the graph (~2.5 hrs) ← first demo-able point ✅

1. **SeedPicker:**
   - The search box calls `/films/search` 200 ms after typing stops
     (debounced), and ignores stale responses.
   - The dropdown shows a small poster, title, year and fan count.
     Arrow keys / Enter / Esc work.
   - Picking a film adds a **chip** (poster + title + ×). Up to 4; the box is
     disabled when full.
   - Optional: a "random film" button to help demo discovery.
2. **NicheDial:** a slider from 0 to 1 (step 0.05), starting at
   `meta.default_alpha` (0.75). Labels: *popular* ↔ *obscure*.
3. **Results:** `/recommend` reruns when seeds or α change (debounced
   ~250 ms). Each card shows:
   - poster (or a plain placeholder for the 6 films without one), title,
     year, "N people in our data love this"
   - the **why**, from `explain.ts`:
     - 1-hop: "3 who love Stalker, 1 who loves Heat"
     - 2-hop: "Two steps out: Stalker → The Thing → this"
   - shared genres, or a "no genres in common" surprise tag
   - a "show path" button (wired up in Phase 3)
   - Plus `warnings` above the list and `reason` instead of the list when
     it's empty.
4. **Loading / error / empty states:** a skeleton while loading, the API's
   message on 400, and a friendly hint before any seed is chosen.

**Check:** the plan 03 demo flow works in the browser. Type "la la", pick La
La Land, add Whiplash, and see Apocalypto and Rocky III at the top with "1 who
loves La La Land, 1 who loves Whiplash." The dial visibly changes the list.

**Done (Dec 2):**
- `SeedPicker`:
  - 200 ms debounced search; a newer search aborts the older one
  - each answer is tagged with its query, so "No films match" never flashes
    before the response arrives
  - ↑/↓/Enter/Esc work, and Backspace in an empty box removes the last chip
  - films already picked are hidden from the dropdown
  - The "random film" button was skipped (optional).
- `NicheDial`: 0–1 in steps of 0.05, starting at `meta.default_alpha`.
- `Results`:
  - cards show the poster (or a lettered tile), title, year, fan line, the
    why from `explain.ts`, the genre tag or surprise tag, and a "show path"
    toggle (it only highlights the card until Phase 3)
  - warnings appear above the list, and `reason` appears when it's empty
- **Loading state:**
  - It's derived, not stored: the answer is "stale" when its request key
    doesn't match what's on screen. So the old list dims the moment the dial
    moves, and the 250 ms-debounced request then replaces it.
  - The skeleton only shows on the very first load.
- `explain.test.ts` (6 tests) was written now rather than in Phase 4.
- **Verified:**
  - the app's exact requests: "la la" puts La La Land first; at α=0.75,
    La La Land + Whiplash gives Apocalypto, Rocky III, Central Station
    ("1 who loves La La Land, 1 who loves Whiplash"), and α=0 gives
    Interstellar, Eternal Sunshine, Dune: Part Two
  - a headless Chrome render mounts with the film count and α=0.75
  - Clicking through it visually still needs a human.

## Phase 3: Graph view (~2.5 hrs) ✅

1. `graph.ts`, a pure function from `/graph/neighborhood` to a graphology
   `Graph`:
   - film nodes sized and colored by role: **seed** large, **rec** medium,
     **via** (in-between film) medium and muted
   - fan nodes as small unlabeled dots
   - edges thin and grey
   - Layout: seeds start near the center, others on a circle, then ~300
     iterations of ForceAtlas2 run synchronously (≤ ~80 nodes, instant).
     Same input → same picture.
2. `GraphView.tsx` renders it with `@react-sigma/core`. It fetches the
   neighborhood after each `/recommend`, for the seeds plus the shown recs.
3. **Interactions:**
   - Hover a node: highlight it and its neighbors, and dim the rest.
   - "Show path" on a result card (or clicking a rec node): highlight that
     rec's `paths` (seed → fans → rec, or seed → fans → via → fans → rec) and
     dim everything else. Click empty space to clear.
   - Click a film node: a small popover with poster, title, and "Add as seed"
     (the design doc's "re-center on it").
4. Show "+130 more fans of La La Land not drawn" from `fans_hidden`.
5. Optional, last: posters inside film nodes (`@sigma/node-image`). Only if
   Phases 2–3 are solid, since it's purely visual.

**Check:** for La La Land + Whiplash, clicking "show path" on Apocalypto lights
up one fan dot connected to both seeds and to Apocalypto.

**Done (Dec 2):**
- `graph.ts`:
  - `buildGraph` (pure, deterministic): seeds on a small circle, the rest on
    a big one, then 300 ForceAtlas2 steps
  - `pathNodes` / `neighborhoodOf` / `edgesWithin` work out what to light up
  - `graph.test.ts` (6 tests)
- **Sigma 4 is a new major with a different styling model**:
  - Styles are declared once, as functions of node state.
  - Highlighting sets sigma's built-in `isHighlighted` state on nodes and
    edges, and sigma derives `hasHighlighted` itself. The styles dim
    everything else, so hovering or showing a path is a state update, not a
    graph rebuild.
  - Custom styles *replace* the defaults, so ours are layered as
    `[DEFAULT_STYLES.nodes, ours]`.
  - **Gotchas found by screenshot:**
    - `itemSizesReference` defaults to `"positions"` (graph units), which
      made nodes huge, so it's set to `"screen"`.
    - `autoRescaleContent: 'labels'` keeps edge labels inside the frame.
- `GraphView.tsx`:
  - hover lights a node + its neighbors
  - "show path" on a card, or clicking a rec node, lights its route, and lit
    fans grow and turn white
  - clicking a film opens a popover with poster, fan count, role and "Add as
    seed" (disabled at 4 seeds)
  - clicking empty space clears both
  - a legend is shown, plus the "+128 more fans of La La Land not drawn" note
- `App.tsx` fetches `/graph/neighborhood` after each `/recommend` answer, for
  its seeds + results. While the next one loads, the old graph stays up but
  dims. Clicking a rec node scrolls its card into view.
- **Layout fix:** the graph panel is sticky and as tall as the window.
  Without that, the grid stretched it to the height of the results list
  (2,600 px), and the graph was drawn off-screen.
- Posters inside nodes (optional item 5) were skipped.
- **Verified** by driving headless Chrome over the DevTools protocol (no
  installs, no console errors):
  - La La Land + Whiplash → "show path" on Apocalypto lights one fan joined
    to both seeds and Apocalypto
  - clicking the node opens the popover, and "Add as seed" adds a third chip
  - The History of Concrete → "show path" on Real Steel lights History of
    Concrete → fan → The Holdovers → fan → Real Steel

## Phase 4: Polish + tests (~1.5 hrs) ✅

- `vitest` tests for the pure parts:
  - `explain.ts`: 1-hop wording, plurals, 2-hop wording
  - `graph.ts`: node and edge counts, roles to sizes, no duplicate edges,
    layout is deterministic
  - `api.ts`: 422 detail → one line
- Visual pass at the recording size (1440×900 or 1920×1080): spacing, long
  titles (e.g. *Which Way Is The Front Line From Here?*), missing posters,
  hover and focus states.
- Accessibility basics: real `<button>`s and `<label>`s, visible focus,
  slider with `aria-valuetext`, posters with alt text.
- A README stub with how to run all three pieces (Neo4j, API, frontend) and
  the TMDB attribution. The full README comes Dec 9 per the design doc.

**Done (Dec 4):**
- **Tests:** 20 vitest tests (explain 6, graph 7, api 7). Most were written
  during Phases 2–3. This phase added "duplicate edges merge into one".
  `uv run pytest` is still 131 passing.
- **Visual pass** (headless Chrome screenshots at 1440×900 and 1920×1080,
  with Borat's 85-character title and the poster-less *Paint Drying*):
  - **Fixed: graph below the fold.** The panel was window-height but started
    about 265 px down, so the bottom (often a seed) was cut off. It's now
    `max(480px, 100vh − 290px)` and still sticky.
  - **Fixed: legend overlapping nodes.** It moved from inside the canvas to
    a row underneath.
  - Long titles wrap cleanly in chips, cards and warnings. Missing posters
    show a lettered tile.
  - There are 17 poster-less films, not the 6 the plan said, and all are
    handled the same way.
- **Accessibility:**
  - one orange `:focus-visible` ring for keyboard focus
  - the slider has `aria-valuetext` ("0.75, favors obscure films")
  - the graph canvas has `role="img"` and a label saying the same
    connections are written out on each card
  - Every control was already a real `<button>`, `<label>` or `<input>`.
  - **Changed:** posters keep `alt=""`. Each one sits next to its title text,
    so it's decorative, and descriptive alt text would make screen readers
    read every title twice.
- **README stub** (`README.md`): what it is, first-time setup, the three run
  commands, a data/privacy note (the graph isn't in the repo, usernames are
  salted hashes, fans are anonymous), tests, layout, and the TMDB logo and
  notice. The README gives no crawl commands; it points to the plans
  instead.

## Phase 5: Demo run-through (~30 min, with you)

Script the demo-video flow and run it end to end, from a cold start:
1. `docker compose start` → `uv run python -m backend` → `npm run dev`
2. Search and add La La Land, then Whiplash. Point out Apocalypto and Rocky III,
   and show their path in the graph (one person who loves both).
3. Move the dial from 0 → 1: canon → *When Marnie Was There* → one-person
   picks.
4. A niche seed (The History of Concrete): the warning, plus 2-hop results.
5. Click a film in the graph → "Add as seed" → the graph and list update.

Note anything awkward to fix on Dec 4 (the schedule's tune/fix day).

---

## Done when
- [ ] `npm run dev` serves the app on localhost:5173 against the local API
- [ ] Search → seeds → recommendations with posters and explanations works
- [ ] Niche dial changes results live. Warnings / reasons / errors display clearly
- [ ] Graph view shows seeds, recs and fans, with "show path" highlighting
- [x] Banner explains a stopped API or database
- [x] TMDB attribution notice + logo in the UI
- [ ] `vitest` passes. Generated API types are up to date
- [ ] Demo flow rehearsed. Project log updated

## Risks
- **New tools (React, Sigma).** Mitigation: Phase 2 alone is a complete
  demo, so the graph can slip without sinking the project. If Sigma fights
  back, fall back to a simpler static path diagram for the selected
  recommendation (seed → fan dots → rec) in plain SVG.
- **Schedule:** Dec 1–3 for the frontend, Dec 4 to fix and tune, Dec 5 to
  record. If behind on Dec 3 evening, cut Phase 3 items in this order:
  posters in nodes → film popover → hover dimming. Keep "show path."
- **API shape changes mid-build** → rerun `npm run gen:api`. TypeScript then
  points at every place that needs updating.
- **TMDB attribution rules** require the notice and their logo. Use TMDB's
  official logo files unchanged, less prominent than the app's own branding.
