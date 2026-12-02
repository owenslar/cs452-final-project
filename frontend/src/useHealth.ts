// Keeps checking GET /health so the UI can say what to start.
// Checks every 3 s while something is down (so it recovers by itself once you
// start Docker or the API) and every 30 s while everything is fine.

import { useEffect, useState } from 'react'
import { ApiError, api } from './api'

export type HealthState =
  | { kind: 'checking' }
  | { kind: 'ok'; films: number }
  | { kind: 'api-down' } // nothing answering on the API port
  | { kind: 'db-down' } //  API up, Neo4j not reachable (503)
  | { kind: 'error'; message: string }

const RETRY_MS = 3_000
const OK_MS = 30_000

export function useHealth(): HealthState {
  const [state, setState] = useState<HealthState>({ kind: 'checking' })

  useEffect(() => {
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>

    async function check() {
      let next: HealthState
      try {
        const health = await api.health()
        next = { kind: 'ok', films: health.films }
      } catch (error) {
        if (error instanceof ApiError && error.status === 0) next = { kind: 'api-down' }
        else if (error instanceof ApiError && error.status === 503) next = { kind: 'db-down' }
        else next = { kind: 'error', message: error instanceof Error ? error.message : String(error) }
      }
      if (cancelled) return
      setState(next)
      timer = setTimeout(check, next.kind === 'ok' ? OK_MS : RETRY_MS)
    }

    check()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [])

  return state
}
