// Search box + chips for up to 4 seed films.
// Searches 200 ms after typing stops; a newer search aborts the older one,
// so a slow response can never overwrite a newer one.

import { useEffect, useId, useState, type KeyboardEvent } from 'react'
import { api, ApiError, type Film, type Meta } from '../api'
import { useDebounced } from '../useDebounced'
import Poster from './Poster'

type Props = {
  seeds: Film[]
  max: number
  meta: Meta | null
  onAdd: (film: Film) => void
  onRemove: (slug: string) => void
}

export default function SeedPicker({ seeds, max, meta, onAdd, onRemove }: Props) {
  const [text, setText] = useState('')
  // The last search answer, tagged with the query it answers.
  const [found, setFound] = useState<{ q: string; films: Film[]; error?: string }>({ q: '', films: [] })
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const query = useDebounced(text.trim(), 200)
  const listId = useId()
  const full = seeds.length >= max

  useEffect(() => {
    if (!query) return
    const controller = new AbortController()
    api
      .search(query, 8, controller.signal)
      .then((films) => {
        setFound({ q: query, films })
        setActive(0)
      })
      .catch((error) => {
        if (controller.signal.aborted) return
        setFound({ q: query, films: [], error: error instanceof ApiError ? error.message : 'Search failed' })
      })
    return () => controller.abort()
  }, [query])

  const picked = new Set(seeds.map((s) => s.slug))
  const searchError = found.q === query ? found.error : undefined
  const options = (found.q === query ? found.films : []).filter((f) => !picked.has(f.slug))
  const settled = found.q === query && query === text.trim() // response is in for what's typed
  const showList = open && query !== '' && (options.length > 0 || settled)

  function choose(film: Film) {
    onAdd(film)
    setText('')
    setActive(0)
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown' && options.length) {
      event.preventDefault()
      setOpen(true)
      setActive((i) => (i + 1) % options.length)
    } else if (event.key === 'ArrowUp' && options.length) {
      event.preventDefault()
      setActive((i) => (i - 1 + options.length) % options.length)
    } else if (event.key === 'Enter' && options[active]) {
      event.preventDefault()
      choose(options[active])
    } else if (event.key === 'Escape') {
      setOpen(false)
    } else if (event.key === 'Backspace' && text === '' && seeds.length) {
      onRemove(seeds[seeds.length - 1].slug)
    }
  }

  return (
    <div className="seed-picker">
      <ul className="chips" aria-label="Your films">
        {seeds.map((film) => (
          <li key={film.slug} className="chip">
            <Poster film={film} meta={meta} className="poster--chip" />
            <span>
              {film.title}
              {film.year && <span className="muted"> ({film.year})</span>}
            </span>
            <button type="button" className="chip__remove" onClick={() => onRemove(film.slug)} aria-label={`Remove ${film.title}`}>
              ×
            </button>
          </li>
        ))}
      </ul>

      <div className="search">
        <input
          type="search"
          value={text}
          disabled={full}
          placeholder={full ? `That's ${max}. Remove one to swap it out.` : seeds.length ? 'Add another film…' : 'Search for a film you love…'}
          onChange={(e) => {
            setText(e.target.value)
            setActive(0)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-activedescendant={showList && options[active] ? `${listId}-${active}` : undefined}
          aria-label="Search films"
          autoComplete="off"
        />
        {showList && (
          <ul className="search__list" id={listId} role="listbox">
            {settled && searchError && <li className="search__note">{searchError}</li>}
            {settled && !searchError && options.length === 0 && <li className="search__note">No films match “{query}”.</li>}
            {options.map((film, i) => (
              <li
                key={film.slug}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                className={`search__option ${i === active ? 'is-active' : ''}`}
                onMouseDown={(e) => e.preventDefault()} // keep focus in the box
                onMouseEnter={() => setActive(i)}
                onClick={() => choose(film)}
              >
                <Poster film={film} meta={meta} className="poster--tiny" />
                <span className="search__title">
                  {film.title}
                  {film.year && <span className="muted"> {film.year}</span>}
                </span>
                <span className="muted small">
                  {film.fan_count} {film.fan_count === 1 ? 'fan' : 'fans'}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <p className="muted small">
        {seeds.length} of {max} picked
      </p>
    </div>
  )
}
