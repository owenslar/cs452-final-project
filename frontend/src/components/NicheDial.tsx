/** Words for screen readers instead of a bare number. */
function describe(alpha: number): string {
  const lean = alpha < 0.25 ? 'favors popular films' : alpha < 0.6 ? 'balanced' : 'favors obscure films'
  return `${alpha.toFixed(2)}, ${lean}`
}

/** The α slider: 0 ranks by raw overlap (popular), 1 strongly favors films few people love. */
export default function NicheDial({ value, onChange }: { value: number; onChange: (alpha: number) => void }) {
  return (
    <div className="niche-dial">
      <label htmlFor="niche-dial">
        Niche dial <span className="muted small">α = {value.toFixed(2)}</span>
      </label>
      <div className="niche-dial__row">
        <span className="muted small">popular</span>
        <input
          id="niche-dial"
          type="range"
          min={0}
          max={1}
          step={0.05}
          value={value}
          aria-valuetext={describe(value)}
          onChange={(e) => onChange(Number(e.target.value))}
        />
        <span className="muted small">obscure</span>
      </div>
    </div>
  )
}
