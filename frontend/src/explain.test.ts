import { describe, expect, it } from 'vitest'
import type { Recommendation } from './api'
import { fanLine, genreNote, whyLines } from './explain'

const film = (over: Partial<Recommendation['film']> = {}) => ({
  slug: 'apocalypto', title: 'Apocalypto', year: 2006, poster_path: null, genres: ['Action', 'Drama'], fan_count: 1, ...over,
})
const rec = (over: Partial<Recommendation> = {}): Recommendation => ({
  rank: 1, film: film(), hops: 1, score: 2, niche_score: 0.5, shared_fans: 1, via: [], through: [], shared_genres: [], ...over,
})

describe('fanLine', () => {
  it('handles one vs many', () => {
    expect(fanLine(1)).toBe('1 person in our data loves this')
    expect(fanLine(1234)).toBe('1,234 people in our data love this')
  })
})

describe('whyLines', () => {
  it('1-hop: people per seed, with singular/plural verbs', () => {
    const r = rec({
      via: [
        { slug: 'stalker', title: 'Stalker', people: 3 },
        { slug: 'heat', title: 'Heat', people: 1 },
      ],
    })
    expect(whyLines(r)).toEqual(['3 who love Stalker, 1 who loves Heat'])
  })

  it('2-hop: one line per route, first one introduced', () => {
    const r = rec({
      hops: 2,
      shared_fans: 0,
      through: [
        { seed: 'stalker', seed_title: 'Stalker', slug: 'the-thing', title: 'The Thing' },
        { seed: 'heat', seed_title: 'Heat', slug: 'ronin', title: 'Ronin' },
      ],
    })
    expect(whyLines(r)).toEqual(['Two steps out: Stalker → The Thing → this', 'or Heat → Ronin → this'])
  })
})

describe('genreNote', () => {
  it('lists shared genres', () => {
    expect(genreNote(rec({ shared_genres: ['Drama'] }))).toEqual({ text: 'Also Drama', surprise: false })
  })
  it('flags a surprise when nothing is shared', () => {
    expect(genreNote(rec())?.surprise).toBe(true)
  })
  it('says nothing when the film has no genres', () => {
    expect(genreNote(rec({ film: film({ genres: [] }) }))).toBeNull()
  })
})
