import type { HealthState } from '../useHealth'

/** Tells you what to start when the API or the database is down. Hidden when all is well. */
export default function StatusBanner({ health }: { health: HealthState }) {
  if (health.kind === 'ok' || health.kind === 'checking') return null

  let title: string
  let fix: string
  switch (health.kind) {
    case 'api-down':
      title = "Can't reach the API."
      fix = 'In the repo root, run: uv run python -m backend'
      break
    case 'db-down':
      title = "The API can't reach the database."
      fix = 'Open Docker Desktop, then run: docker compose start (about 20 s to start)'
      break
    case 'error':
      title = 'Something went wrong talking to the API.'
      fix = health.message
      break
  }

  return (
    <div className="status-banner" role="alert">
      <strong>{title}</strong> <code>{fix}</code>
      <span className="status-banner__retry">Checking again every few seconds…</span>
    </div>
  )
}
