// Page layout and top-level state.
// Phase 1: shell (header, status banner, placeholders, TMDB attribution).
// Phase 2 fills the controls and results; Phase 3 the graph (plans/04-frontend.md).

import { useEffect, useState } from 'react'
import { api, type Meta } from './api'
import StatusBanner from './components/StatusBanner'
import { useHealth } from './useHealth'

export default function App() {
  const health = useHealth()
  const [meta, setMeta] = useState<Meta | null>(null)

  // /meta doesn't need the database, only the API. Load it once the API answers.
  const apiUp = health.kind === 'ok' || health.kind === 'db-down'
  useEffect(() => {
    if (!apiUp || meta) return
    api.meta().then(setMeta).catch(() => {}) // retried on the next health change
  }, [apiUp, meta])

  return (
    <div className="app">
      <header className="app-header">
        <div>
          <h1>Four Degrees</h1>
          <p className="tagline">Pick films you love. Find what the people who love them love.</p>
        </div>
        {health.kind === 'ok' && <p className="muted small">{health.films.toLocaleString()} films in the graph</p>}
      </header>

      <StatusBanner health={health} />

      <section className="controls panel" aria-label="Your films">
        <p className="muted">Seed picker and niche dial go here (Phase 2).</p>
      </section>

      <main className="workspace">
        <section className="panel results" aria-label="Recommendations">
          <h2>Recommendations</h2>
          <p className="muted">Pick up to 4 films you love to get started.</p>
        </section>
        <section className="panel graph" aria-label="Graph">
          <h2>How they connect</h2>
          <p className="muted">The graph view goes here (Phase 3).</p>
        </section>
      </main>

      <footer className="app-footer">
        <a href="https://www.themoviedb.org/" target="_blank" rel="noreferrer">
          <img src="/tmdb-logo.svg" alt="TMDB" className="tmdb-logo" />
        </a>
        <span>
          {meta?.attribution ?? 'This product uses the TMDB API but is not endorsed or certified by TMDB.'}
        </span>
        <span className="muted">Film data and posters from TMDB. Favorites from public Letterboxd profiles.</span>
      </footer>
    </div>
  )
}
