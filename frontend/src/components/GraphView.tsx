// The "how they connect" graph: seeds, recommendations, in-between films and
// the anonymous fans linking them (from POST /graph/neighborhood).
// - hover a node: it and its neighbors stay lit, the rest dims
// - "show path" on a card, or clicking a rec: lights up why it was recommended
// - click a film: popover with "Add as seed"; click empty space to clear
// Highlighting uses sigma 4's built-in isHighlighted state, which the styles
// below turn into dimming. No graph rebuild, just a state update.

import { SigmaContainer, useRegisterEvents, useSigma } from '@react-sigma/core'
import { useEffect, useMemo, useState } from 'react'
import { DEFAULT_STYLES } from 'sigma'
import type { SigmaOptions } from 'sigma/types'
import type { Film, Meta, NeighborhoodResponse } from '../api'
import { buildGraph, edgesWithin, filmId, neighborhoodOf, pathNodes, type NodeAttrs } from '../graph'
import Poster from './Poster'

const DIM_NODE = '#3a3f47'
const DIM_EDGE = '#262a30'
const EDGE = '#4a505a'
const LIT_EDGE = '#c9ccd1'
const LABEL = '#e8e6e3'

type Lit = { isHighlighted: boolean }
type GraphLit = { hasHighlighted: boolean }
const dimmed = (state: Lit, graphState: GraphLit) => graphState.hasHighlighted && !state.isHighlighted

const SIGMA_OPTIONS: Partial<SigmaOptions> = {
  settings: {
    itemSizesReference: 'screen', // sigma 4 defaults to graph units; we want pixels
    autoRescaleContent: 'labels', // fit labels in the frame too, not just node centers
    labelRenderedSizeThreshold: 6,
    labelDensity: 0.6,
  },
  styles: {
    nodes: [
      DEFAULT_STYLES.nodes,
      {
        color: (attrs, state, graphState) => {
          const { role, color } = attrs as NodeAttrs
          if (dimmed(state, graphState)) return DIM_NODE
          return role === 'fan' && state.isHighlighted ? LIT_EDGE : color
        },
        // Lit fans grow a little so the people behind a path are easy to spot.
        size: (attrs, state) => {
          const { role, size } = attrs as NodeAttrs
          if (role === 'fan' && state.isHighlighted) return size * 1.8
          return state.isHovered ? size * 1.2 : size
        },
        depth: (_attrs, state) => (state.isHovered || state.isHighlighted ? 'topNodes' : 'nodes'),
        labelColor: LABEL,
        labelSize: 13,
        labelFont: 'system-ui, -apple-system, "Segoe UI", sans-serif',
        // Seeds always labelled; others when there's room, or when lit.
        labelVisibility: (attrs, state, graphState) => {
          const role = (attrs as NodeAttrs).role
          if (role === 'fan' || dimmed(state, graphState)) return 'hidden'
          if (role === 'seed' || state.isHovered || state.isHighlighted) return 'visible'
          return 'auto'
        },
        backdropColor: '#262a31',
        backdropShadowColor: 'rgba(0, 0, 0, 0.6)',
        cursor: (attrs) => ((attrs as NodeAttrs).kind === 'film' ? 'pointer' : 'default'),
      },
    ],
    edges: [
      DEFAULT_STYLES.edges,
      {
        color: (_attrs, state, graphState) =>
          state.isHighlighted ? LIT_EDGE : graphState.hasHighlighted ? DIM_EDGE : EDGE,
        size: (_attrs, state) => (state.isHighlighted ? 2 : 1),
      },
    ],
  },
}

type Popover = { node: string; x: number; y: number }

type Props = {
  data: NeighborhoodResponse | null
  stale: boolean
  error: string | null
  meta: Meta | null
  focused: string | null
  onFocus: (recSlug: string | null) => void
  seedSlugs: string[]
  canAddSeed: boolean
  onAddSeed: (film: Film) => void
}

export default function GraphView({ data, stale, error, meta, focused, onFocus, seedSlugs, canAddSeed, onAddSeed }: Props) {
  const graph = useMemo(() => (data ? buildGraph(data) : null), [data])
  const [popover, setPopover] = useState<Popover | null>(null)
  const [hovered, setHovered] = useState<string | null>(null)
  const [shownGraph, setShownGraph] = useState(graph)
  if (shownGraph !== graph) {
    // New graph: old popover/hover point at nodes that may not exist any more.
    setShownGraph(graph)
    setPopover(null)
    setHovered(null)
  }

  if (error) return <p className="error">{error}</p>
  if (!data || !graph) return <p className="muted">The graph appears once you have recommendations.</p>

  const popFilm = popover ? data.nodes.find((n) => n.id === popover.node && n.kind === 'film') : undefined
  const titles = new Map(data.nodes.flatMap((n) => (n.kind === 'film' ? [[n.slug, n.title] as const] : [])))
  const hidden = Object.entries(data.fans_hidden).filter(([, n]) => n > 0)

  return (
    <>
      <div
        className={`graph-canvas ${stale ? 'is-stale' : ''}`}
        role="img"
        aria-label="Graph of your films, their recommendations, and the anonymous fans linking them. The same connections are written out on each recommendation card."
      >
        <SigmaContainer graph={graph} options={SIGMA_OPTIONS} className="graph-sigma">
          <Interactions
            data={data}
            focused={focused}
            hovered={hovered}
            onHover={setHovered}
            onClickNode={(node, x, y) => {
              const attrs = graph.getNodeAttributes(node)
              if (attrs.kind !== 'film') return
              setPopover({ node, x, y })
              if (attrs.role === 'rec' && attrs.slug) onFocus(attrs.slug)
            }}
            onClickStage={() => {
              setPopover(null)
              onFocus(null)
            }}
          />
        </SigmaContainer>
        {popFilm && popFilm.kind === 'film' && popover && (
          <div className="graph-popover" style={{ left: popover.x + 12, top: popover.y + 12 }}>
            <Poster film={popFilm} meta={meta} className="poster--card" />
            <div>
              <strong>{popFilm.title}</strong>
              {popFilm.year && <span className="muted"> {popFilm.year}</span>}
              <p className="muted small">
                {popFilm.fan_count} {popFilm.fan_count === 1 ? 'fan' : 'fans'} · {popFilm.role === 'via' ? 'in-between film' : popFilm.role}
              </p>
              {seedSlugs.includes(popFilm.slug) ? (
                <p className="muted small">Already one of your films</p>
              ) : (
                <button
                  type="button"
                  className="button-small"
                  disabled={!canAddSeed}
                  title={canAddSeed ? undefined : 'You already have 4. Remove one first.'}
                  onClick={() => {
                    const { slug, title, year, poster_path, genres, fan_count } = popFilm
                    onAddSeed({ slug, title, year, poster_path, genres, fan_count })
                    setPopover(null)
                  }}
                >
                  Add as seed
                </button>
              )}
            </div>
            <button type="button" className="chip__remove graph-popover__close" aria-label="Close" onClick={() => setPopover(null)}>
              ×
            </button>
          </div>
        )}
      </div>
      <Legend />
      {hidden.length > 0 && (
        <p className="muted small graph-note">
          Showing a sample of fans:{' '}
          {hidden.map(([slug, n], i) => (
            <span key={slug}>
              {i > 0 && ', '}+{n} more fans of {titles.get(slug) ?? slug} not drawn
            </span>
          ))}
          .
        </p>
      )}
    </>
  )
}

type InteractionProps = {
  data: NeighborhoodResponse
  focused: string | null
  hovered: string | null
  onHover: (node: string | null) => void
  onClickNode: (node: string, x: number, y: number) => void
  onClickStage: () => void
}

/** Lives inside SigmaContainer (needs its context). Wires events and pushes
 *  the highlight set into sigma's node/edge state. */
function Interactions({ data, focused, hovered, onHover, onClickNode, onClickStage }: InteractionProps) {
  const sigma = useSigma()
  const registerEvents = useRegisterEvents()

  useEffect(() => {
    registerEvents({
      enterNode: ({ node }) => onHover(node),
      leaveNode: () => onHover(null),
      clickNode: ({ node, event }) => onClickNode(node, event.x, event.y),
      clickStage: () => onClickStage(),
    })
  }, [registerEvents, onHover, onClickNode, onClickStage])

  useEffect(() => {
    const graph = sigma.getGraph()
    // Hover wins while the mouse is on a node; otherwise the focused path.
    const lit = hovered
      ? neighborhoodOf(graph, hovered)
      : focused
        ? pathNodes(data, focused)
        : new Set<string>()
    if (focused && !hovered && !graph.hasNode(filmId(focused))) lit.clear()
    const litEdges = edgesWithin(graph, lit)
    const nodes = graph.nodes()
    sigma.setNodesState(nodes.filter((n) => lit.has(n)), { isHighlighted: true })
    sigma.setNodesState(nodes.filter((n) => !lit.has(n)), { isHighlighted: false })
    const edges = graph.edges()
    sigma.setEdgesState(edges.filter((e) => litEdges.has(e)), { isHighlighted: true })
    sigma.setEdgesState(edges.filter((e) => !litEdges.has(e)), { isHighlighted: false })
  }, [sigma, data, focused, hovered])

  return null
}

function Legend() {
  return (
    <ul className="graph-legend small" aria-label="Legend">
      <li><span className="dot" style={{ background: 'var(--accent)' }} /> your films</li>
      <li><span className="dot" style={{ background: 'var(--rec)' }} /> recommended</li>
      <li><span className="dot" style={{ background: 'var(--via)' }} /> in-between</li>
      <li><span className="dot dot--small" style={{ background: '#7d838c' }} /> a fan (anonymous)</li>
    </ul>
  )
}
