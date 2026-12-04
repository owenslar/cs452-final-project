// Page layout and top-level state: the seeds, the niche dial, the results,
// the graph, and which result's path is highlighted (plans/04-frontend.md).

import { useEffect, useState } from 'react'
import { api, ApiError, type Film, type Meta, type NeighborhoodResponse, type RecommendResponse } from './api'
import GraphView from './components/GraphView'
import NicheDial from './components/NicheDial'
import Results, { type ResultsState } from './components/Results'
import SeedPicker from './components/SeedPicker'
import StatusBanner from './components/StatusBanner'
import { useDebounced } from './useDebounced'
import { useHealth } from './useHealth'

const FALLBACK_MAX_SEEDS = 4
const FALLBACK_ALPHA = 0.75
const RESULT_LIMIT = 20

type Outcome = { key: string; data?: RecommendResponse; error?: string }
type GraphOutcome = { key: string; data?: NeighborhoodResponse; error?: string }

const message = (error: unknown) => (error instanceof ApiError ? error.message : String(error))

export default function App() {
  const health = useHealth()
  const [meta, setMeta] = useState<Meta | null>(null)

  // /meta doesn't need the database, only the API. Load it once the API answers.
  const apiUp = health.kind === 'ok' || health.kind === 'db-down'
  useEffect(() => {
    if (!apiUp || meta) return
    api.meta().then(setMeta).catch(() => {}) // retried on the next health change
  }, [apiUp, meta])

  const [seeds, setSeeds] = useState<Film[]>([])
  const [alphaChoice, setAlphaChoice] = useState<number | null>(null) // null = the API's default
  const [focused, setFocused] = useState<string | null>(null) // rec slug whose path is shown
  const [outcome, setOutcome] = useState<Outcome | null>(null) // last /recommend answer
  const maxSeeds = meta?.max_seeds ?? FALLBACK_MAX_SEEDS
  const alpha = alphaChoice ?? meta?.default_alpha ?? FALLBACK_ALPHA

  // Rerun /recommend 250 ms after seeds or α stop changing. The key is a
  // string so the debounce only restarts on a real change.
  const key = JSON.stringify({ alpha, slugs: seeds.map((s) => s.slug) })
  const request = useDebounced(key, 250)
  useEffect(() => {
    const { alpha: requestAlpha, slugs } = JSON.parse(request) as { alpha: number; slugs: string[] }
    if (slugs.length === 0) return
    const controller = new AbortController()
    api
      .recommend({ seeds: slugs, alpha: requestAlpha, limit: RESULT_LIMIT }, controller.signal)
      .then((data) => setOutcome({ key: request, data }))
      .catch((error) => {
        if (controller.signal.aborted) return
        setOutcome({ key: request, error: message(error) })
      })
    return () => controller.abort()
  }, [request])

  // Loading = the answer we have isn't for what's on screen now.
  let results: ResultsState
  if (seeds.length === 0) results = { kind: 'idle' }
  else if (outcome?.key !== key) results = { kind: 'loading', previous: outcome?.data ?? null }
  else if (outcome.error !== undefined) results = { kind: 'error', message: outcome.error }
  else results = { kind: 'done', data: outcome.data! }

  // After each /recommend answer, fetch the graph for its seeds + results.
  const [graphOutcome, setGraphOutcome] = useState<GraphOutcome | null>(null)
  useEffect(() => {
    if (!outcome?.data) return
    const { key: forKey, data } = outcome
    const controller = new AbortController()
    api
      .neighborhood(
        { seeds: data.seeds.map((s) => s.slug), recs: data.results.map((r) => r.film.slug) },
        controller.signal,
      )
      .then((graph) => setGraphOutcome({ key: forKey, data: graph }))
      .catch((error) => {
        if (controller.signal.aborted) return
        setGraphOutcome({ key: forKey, error: message(error) })
      })
    return () => controller.abort()
  }, [outcome])
  const graphCurrent = graphOutcome?.key === key

  // Clicking a rec in the graph focuses it; bring its card into view too.
  useEffect(() => {
    if (focused) document.getElementById(`rec-${focused}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [focused])

  function addSeed(film: Film) {
    setSeeds((current) =>
      current.length >= maxSeeds || current.some((s) => s.slug === film.slug) ? current : [...current, film],
    )
    setFocused(null)
  }

  function removeSeed(slug: string) {
    setSeeds((current) => current.filter((s) => s.slug !== slug))
    setFocused(null)
  }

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
        <SeedPicker seeds={seeds} max={maxSeeds} meta={meta} onAdd={addSeed} onRemove={removeSeed} />
        <NicheDial value={alpha} onChange={setAlphaChoice} />
      </section>

      <main className="workspace">
        <section className="panel results" aria-label="Recommendations">
          <h2>Recommendations</h2>
          <Results state={results} meta={meta} focused={focused} onFocus={setFocused} />
        </section>
        <section className="panel graph" aria-label="Graph">
          <h2>How they connect</h2>
          {seeds.length === 0 ? (
            <p className="muted">Your films, their recommendations, and the fans linking them show up here.</p>
          ) : (
            <GraphView
              data={graphOutcome?.data ?? null}
              stale={!graphCurrent}
              error={graphCurrent ? (graphOutcome?.error ?? null) : null}
              meta={meta}
              focused={focused}
              onFocus={setFocused}
              seedSlugs={seeds.map((s) => s.slug)}
              canAddSeed={seeds.length < maxSeeds}
              onAddSeed={addSeed}
            />
          )}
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
