import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, formatDetail, posterUrl } from './api'

describe('formatDetail', () => {
  it('passes plain messages through (400 / 404 / 503)', () => {
    expect(formatDetail('films not in the graph: nope')).toBe('films not in the graph: nope')
  })

  it("turns FastAPI's 422 issue list into one line, without 'body'/'query'", () => {
    const detail = [
      { loc: ['body', 'seeds'], msg: 'List should have at most 4 items after validation, not 5' },
      { loc: ['body', 'alpha'], msg: 'Input should be less than or equal to 1' },
    ]
    expect(formatDetail(detail)).toBe(
      'seeds: List should have at most 4 items after validation, not 5; alpha: Input should be less than or equal to 1',
    )
  })

  it('has a fallback for anything else', () => {
    expect(formatDetail(undefined)).toBe('Something went wrong')
  })
})

describe('request errors', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('a network failure becomes status 0 with a hint', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    const error = await api.health().catch((e) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(0)
    expect(error.message).toContain('uv run python -m backend')
  })

  it("an HTTP error carries the status and the API's detail", async () => {
    const body = { detail: 'Database unavailable. Is Docker running? Try: docker compose start' }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 503 })))
    const error = await api.health().catch((e) => e)
    expect(error.status).toBe(503)
    expect(error.message).toContain('docker compose start')
  })

  it('posts JSON bodies', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('{"seeds":[],"results":[],"warnings":[],"reason":null}'))
    vi.stubGlobal('fetch', fetchMock)
    await api.recommend({ seeds: ['la-la-land'] })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toMatch(/\/recommend$/)
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ seeds: ['la-la-land'] })
  })
})

describe('posterUrl', () => {
  const meta = { poster_base_url: 'https://image.tmdb.org/t/p/w342' } as Parameters<typeof posterUrl>[0]

  it('joins base and path, or gives null', () => {
    expect(posterUrl(meta, '/abc.jpg')).toBe('https://image.tmdb.org/t/p/w342/abc.jpg')
    expect(posterUrl(meta, null)).toBeNull()
    expect(posterUrl(null, '/abc.jpg')).toBeNull()
  })
})
