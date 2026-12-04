import type { Meta, Recommendation, RecommendResponse } from '../api'
import { fanLine, genreNote, whyLines } from '../explain'
import Poster from './Poster'

export type ResultsState =
  | { kind: 'idle' } // no seeds yet
  | { kind: 'loading'; previous: RecommendResponse | null }
  | { kind: 'error'; message: string }
  | { kind: 'done'; data: RecommendResponse }

type Props = {
  state: ResultsState
  meta: Meta | null
  focused: string | null
  onFocus: (slug: string | null) => void
}

export default function Results({ state, meta, focused, onFocus }: Props) {
  if (state.kind === 'idle') {
    return (
      <p className="muted">
        Pick up to 4 films you love. We'll find films loved by the people who love them, the weirder the better.
      </p>
    )
  }
  if (state.kind === 'error') return <p className="error">{state.message}</p>

  const data = state.kind === 'done' ? state.data : state.previous
  if (!data) return <Skeleton />

  return (
    <div className={state.kind === 'loading' ? 'is-stale' : ''} aria-busy={state.kind === 'loading'}>
      {data.warnings.map((w) => (
        <p key={w} className="warning small">
          {w}
        </p>
      ))}
      {data.results.length === 0 ? (
        <p className="muted">{data.reason ?? 'No recommendations for these films.'}</p>
      ) : (
        <ol className="results-list">
          {data.results.map((rec) => (
            <Card
              key={rec.film.slug}
              rec={rec}
              meta={meta}
              focused={focused === rec.film.slug}
              onFocus={() => onFocus(focused === rec.film.slug ? null : rec.film.slug)}
            />
          ))}
        </ol>
      )}
    </div>
  )
}

function Card({ rec, meta, focused, onFocus }: { rec: Recommendation; meta: Meta | null; focused: boolean; onFocus: () => void }) {
  const genre = genreNote(rec)
  const why = whyLines(rec)
  return (
    <li id={`rec-${rec.film.slug}`} className={`card ${focused ? 'is-focused' : ''}`}>
      <Poster film={rec.film} meta={meta} className="poster--card" />
      <div className="card__body">
        <h3 className="card__title">
          <span className="card__rank">{rec.rank}.</span> {rec.film.title}
          {rec.film.year && <span className="muted"> {rec.film.year}</span>}
        </h3>
        <p className="muted small">{fanLine(rec.film.fan_count)}</p>
        {why.map((line) => (
          <p key={line} className={`card__why ${rec.hops === 2 ? 'card__why--far' : ''}`}>
            {line}
          </p>
        ))}
        <div className="card__footer">
          {genre && <span className={`tag ${genre.surprise ? 'tag--surprise' : ''}`}>{genre.text}</span>}
          <button type="button" className="link-button" onClick={onFocus} aria-pressed={focused}>
            {focused ? 'hide path' : 'show path'}
          </button>
        </div>
      </div>
    </li>
  )
}

function Skeleton() {
  return (
    <ol className="results-list" aria-busy="true" aria-label="Loading">
      {[0, 1, 2, 3].map((i) => (
        <li key={i} className="card card--skeleton">
          <div className="poster poster--card" />
          <div className="card__body">
            <div className="bar" style={{ width: '60%' }} />
            <div className="bar" style={{ width: '35%' }} />
            <div className="bar" style={{ width: '80%' }} />
          </div>
        </li>
      ))}
    </ol>
  )
}
