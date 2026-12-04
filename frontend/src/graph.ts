// Turns a /graph/neighborhood answer into a laid-out graphology graph, plus
// the pure "what should light up" helpers GraphView uses. No React, no sigma,
// so it's all testable in node (graph.test.ts).

import Graph from 'graphology'
import forceAtlas2 from 'graphology-layout-forceatlas2'
import type { NeighborhoodResponse } from './api'

export type Role = 'seed' | 'rec' | 'via' | 'fan'

export type NodeAttrs = {
  kind: 'film' | 'fan'
  role: Role
  slug?: string // films only
  label?: string // films only; fans stay anonymous dots
  x: number
  y: number
  size: number
  color: string
}

// Same palette as styles.css (--accent / --rec / --via / --muted).
export const COLORS: Record<Role, string> = {
  seed: '#e0a35a',
  rec: '#6fb7a8',
  via: '#8a8fb8',
  fan: '#7d838c',
}
export const SIZES: Record<Role, number> = { seed: 16, rec: 8, via: 7, fan: 3 }
export const LAYOUT_ITERATIONS = 300

export const filmId = (slug: string) => `film:${slug}`

/** Build and lay out the graph. Same input → same positions (no randomness:
 *  seeds start near the center, everything else evenly on a circle, then a
 *  fixed number of ForceAtlas2 steps). */
export function buildGraph(data: NeighborhoodResponse): Graph<NodeAttrs> {
  const graph = new Graph<NodeAttrs>({ type: 'undirected', multi: false })
  const seeds = data.nodes.filter((n) => n.kind === 'film' && n.role === 'seed')
  const others = data.nodes.filter((n) => !(n.kind === 'film' && n.role === 'seed'))

  seeds.forEach((node, i) => {
    if (node.kind !== 'film') return
    const angle = (2 * Math.PI * i) / seeds.length
    const r = seeds.length > 1 ? 1 : 0
    graph.addNode(node.id, {
      kind: 'film', role: 'seed', slug: node.slug, label: node.title,
      x: r * Math.cos(angle), y: r * Math.sin(angle), size: SIZES.seed, color: COLORS.seed,
    })
  })
  others.forEach((node, i) => {
    const angle = (2 * Math.PI * i) / others.length
    const position = { x: 10 * Math.cos(angle), y: 10 * Math.sin(angle) }
    if (node.kind === 'film') {
      graph.addNode(node.id, {
        kind: 'film', role: node.role, slug: node.slug, label: node.title,
        ...position, size: SIZES[node.role], color: COLORS[node.role],
      })
    } else {
      graph.addNode(node.id, { kind: 'fan', role: 'fan', ...position, size: SIZES.fan, color: COLORS.fan })
    }
  })
  for (const edge of data.edges) {
    if (graph.hasNode(edge.source) && graph.hasNode(edge.target)) graph.mergeEdge(edge.source, edge.target)
  }

  if (graph.order > 1) {
    forceAtlas2.assign(graph, {
      iterations: LAYOUT_ITERATIONS,
      settings: { ...forceAtlas2.inferSettings(graph), gravity: 1, scalingRatio: 8, barnesHutOptimize: false },
    })
  }
  return graph
}

/** Node ids on the routes that explain one recommendation:
 *  seed → fans → rec, or seed → fans → in-between film → fans → rec. */
export function pathNodes(data: NeighborhoodResponse, recSlug: string): Set<string> {
  const ids = new Set<string>()
  const routes = data.paths[recSlug]
  if (!routes) return ids
  ids.add(filmId(recSlug))
  for (const route of routes) {
    ids.add(filmId(route.seed))
    if (route.through) ids.add(filmId(route.through))
    route.fans.forEach((fan) => ids.add(fan))
  }
  return ids
}

/** A node and everything it touches (for hover). */
export function neighborhoodOf(graph: Graph, node: string): Set<string> {
  return graph.hasNode(node) ? new Set([node, ...graph.neighbors(node)]) : new Set()
}

/** Edges with both ends in `nodes`, the lines to light up alongside them. */
export function edgesWithin(graph: Graph, nodes: Set<string>): Set<string> {
  const edges = new Set<string>()
  graph.forEachEdge((edge, _attrs, source, target) => {
    if (nodes.has(source) && nodes.has(target)) edges.add(edge)
  })
  return edges
}
