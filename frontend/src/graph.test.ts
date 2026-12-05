import { describe, expect, it } from 'vitest'
import type { NeighborhoodResponse } from './api'
import { COLORS, SIZES, buildGraph, edgesWithin, neighborhoodOf, pathNodes } from './graph'

const film = (slug: string, role: 'seed' | 'rec' | 'via') => ({
  id: `film:${slug}`, kind: 'film' as const, role, slug, title: slug.toUpperCase(),
  year: 2000, poster_path: null, genres: [], fan_count: 3,
})
const fan = (n: number) => ({ id: `fan-${n}`, kind: 'fan' as const, films: 2 })

// Seeds A, B. fan-1 loves A + B + R1 (1-hop). R2 is 2-hop: A -fan-2- V -fan-3- R2.
const data: NeighborhoodResponse = {
  nodes: [film('a', 'seed'), film('b', 'seed'), film('r1', 'rec'), film('r2', 'rec'), film('v', 'via'), fan(1), fan(2), fan(3)],
  edges: [
    { source: 'fan-1', target: 'film:a' },
    { source: 'fan-1', target: 'film:b' },
    { source: 'fan-1', target: 'film:r1' },
    { source: 'fan-2', target: 'film:a' },
    { source: 'fan-2', target: 'film:v' },
    { source: 'fan-3', target: 'film:v' },
    { source: 'fan-3', target: 'film:r2' },
  ],
  paths: {
    r1: [
      { seed: 'a', through: null, fans: ['fan-1'] },
      { seed: 'b', through: null, fans: ['fan-1'] },
    ],
    r2: [{ seed: 'a', through: 'v', fans: ['fan-2', 'fan-3'] }],
  },
  fans_hidden: { a: 10 },
}

describe('buildGraph', () => {
  it('has every node and edge, styled by role', () => {
    const g = buildGraph(data)
    expect(g.order).toBe(8)
    expect(g.size).toBe(7)
    expect(g.getNodeAttribute('film:a', 'size')).toBe(SIZES.seed)
    expect(g.getNodeAttribute('film:v', 'color')).toBe(COLORS.via)
    expect(g.getNodeAttribute('fan-1', 'label')).toBeUndefined() // fans stay anonymous
  })

  it('is deterministic: same input, same picture', () => {
    const one = buildGraph(data)
    const two = buildGraph(data)
    for (const node of one.nodes()) {
      expect(two.getNodeAttribute(node, 'x')).toBe(one.getNodeAttribute(node, 'x'))
      expect(two.getNodeAttribute(node, 'y')).toBe(one.getNodeAttribute(node, 'y'))
      expect(Number.isFinite(one.getNodeAttribute(node, 'x'))).toBe(true)
    }
  })

  it('merges duplicate edges (either direction) into one', () => {
    const extra = [{ source: 'fan-1', target: 'film:a' }, { source: 'film:a', target: 'fan-1' }]
    const g = buildGraph({ ...data, edges: [...data.edges, ...extra] })
    expect(g.size).toBe(7)
  })

  it('skips edges to nodes it was not sent', () => {
    const g = buildGraph({ ...data, edges: [...data.edges, { source: 'fan-9', target: 'film:a' }] })
    expect(g.size).toBe(7)
  })
})

describe('highlighting', () => {
  const g = buildGraph(data)

  it('1-hop path: seeds, the shared fan, the rec', () => {
    const nodes = pathNodes(data, 'r1')
    expect([...nodes].sort()).toEqual(['fan-1', 'film:a', 'film:b', 'film:r1'])
    expect(edgesWithin(g, nodes).size).toBe(3)
  })

  it('2-hop path goes through the in-between film', () => {
    const nodes = pathNodes(data, 'r2')
    expect([...nodes].sort()).toEqual(['fan-2', 'fan-3', 'film:a', 'film:r2', 'film:v'])
    expect(edgesWithin(g, nodes).size).toBe(4)
  })

  it('unknown rec lights nothing; hover = node + neighbors', () => {
    expect(pathNodes(data, 'nope').size).toBe(0)
    expect([...neighborhoodOf(g, 'fan-1')].sort()).toEqual(['fan-1', 'film:a', 'film:b', 'film:r1'])
  })
})
