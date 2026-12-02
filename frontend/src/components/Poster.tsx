import { posterUrl, type Film, type Meta } from '../api'

/** A TMDB poster, or a plain tile with the title for the few films without one. */
export default function Poster({ film, meta, className = '' }: { film: Film; meta: Meta | null; className?: string }) {
  const url = posterUrl(meta, film.poster_path)
  if (!url) {
    return (
      <div className={`poster poster--empty ${className}`} aria-hidden="true">
        {film.title.slice(0, 1)}
      </div>
    )
  }
  return <img className={`poster ${className}`} src={url} alt="" loading="lazy" />
}
