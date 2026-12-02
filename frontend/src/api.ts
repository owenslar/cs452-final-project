// Typed wrappers around the Four Degrees API (backend/app.py).
// Types come from src/api-types.ts, generated from the API's /openapi.json
// (npm run gen:api), so a changed field shows up here as a type error.

import type { components } from './api-types'

type Schemas = components['schemas']
export type Film = Schemas['Film']
export type SeedFilm = Schemas['SeedFilm']
export type Meta = Schemas['Meta']
export type Health = Schemas['Health']
export type RecommendRequest = Schemas['RecommendRequest']
export type RecommendResponse = Schemas['RecommendResponse']
export type Recommendation = Schemas['Recommendation']
export type NeighborhoodRequest = Schemas['NeighborhoodRequest']
export type NeighborhoodResponse = Schemas['NeighborhoodResponse']

export const API_URL: string = (import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '')

/** Any failed API call. status 0 = the API couldn't be reached at all. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type ValidationIssue = { loc?: (string | number)[]; msg?: string }

/** The API's `detail` as one readable line. 422s carry a list of issues;
 *  400/404/503 carry a plain string. */
export function formatDetail(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((issue: ValidationIssue) => {
        const where = (issue.loc ?? []).filter((part) => part !== 'body' && part !== 'query').join('.')
        return where ? `${where}: ${issue.msg ?? 'invalid'}` : (issue.msg ?? 'invalid')
      })
      .join('; ')
  }
  return 'Something went wrong'
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_URL}${path}`, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error // a newer request replaced this one
    throw new ApiError(0, "Can't reach the API. Is it running? (uv run python -m backend)")
  }
  if (!response.ok) {
    let detail: unknown
    try {
      detail = (await response.json()).detail
    } catch {
      detail = response.statusText
    }
    throw new ApiError(response.status, formatDetail(detail))
  }
  return (await response.json()) as T
}

function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

export const api = {
  health: () => request<Health>('/health'),
  meta: () => request<Meta>('/meta'),
  search: (q: string, limit = 8, signal?: AbortSignal) =>
    request<Film[]>(`/films/search?${new URLSearchParams({ q, limit: String(limit) })}`, { signal }),
  film: (slug: string) => request<SeedFilm>(`/films/${encodeURIComponent(slug)}`),
  recommend: (body: RecommendRequest, signal?: AbortSignal) =>
    postJson<RecommendResponse>('/recommend', body, signal),
  neighborhood: (body: NeighborhoodRequest, signal?: AbortSignal) =>
    postJson<NeighborhoodResponse>('/graph/neighborhood', body, signal),
}

/** Full poster URL, or null for the few films without one. */
export function posterUrl(meta: Meta | null, path: string | null | undefined): string | null {
  return meta && path ? `${meta.poster_base_url}${path}` : null
}
