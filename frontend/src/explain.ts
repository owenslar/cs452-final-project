// Plain-English "why" lines for a recommendation card. Pure functions, so
// they're easy to test (explain.test.ts).

import type { Recommendation } from './api'

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many)

/** "3 people in our data love this" (fan_count = how many favorited it). */
export function fanLine(fanCount: number): string {
  return `${fanCount.toLocaleString()} ${plural(fanCount, 'person', 'people')} in our data ${plural(fanCount, 'loves', 'love')} this`
}

/** Why it was recommended.
 *  1-hop: ["3 who love Stalker, 1 who loves Heat"]
 *  2-hop: ["Two steps out: Stalker → The Thing → this", "or Heat → Ronin → this"] */
export function whyLines(rec: Recommendation): string[] {
  if (rec.hops === 1) {
    if (rec.via.length === 0) return []
    return [rec.via.map((v) => `${v.people} who ${plural(v.people, 'loves', 'love')} ${v.title}`).join(', ')]
  }
  return rec.through.map((t, i) => `${i === 0 ? 'Two steps out: ' : 'or '}${t.seed_title} → ${t.title} → this`)
}

/** "Also Drama, Music", a surprise tag when nothing is shared, or null when
 *  the film has no genres to compare. */
export function genreNote(rec: Recommendation): { text: string; surprise: boolean } | null {
  if (rec.film.genres.length === 0) return null
  if (rec.shared_genres.length === 0) return { text: 'No genres in common: a surprise pick', surprise: true }
  return { text: `Also ${rec.shared_genres.join(', ')}`, surprise: false }
}
