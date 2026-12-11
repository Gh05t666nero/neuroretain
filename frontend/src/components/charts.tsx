/* Grafik kecil berbasis SVG, tanpa pustaka grafik. Tiap grafik punya teks atau tabel kembaran
   untuk pembaca layar; svg-nya sendiri disembunyikan dari pohon aksesibilitas. */
import type { ReactNode } from 'react'

/** Arc of ticks, filled up to ``value`` in [0, 1]; used for one share such as engagement. */
export function TickGauge({ value, children, ticks = 36 }: { value: number; children: ReactNode; ticks?: number }) {
  const filled = Math.round(Math.max(0, Math.min(1, value)) * ticks)
  return (
    <div className="relative mx-auto aspect-[2/1.15] w-full max-w-64">
      <svg viewBox="0 0 200 115" className="size-full" aria-hidden="true">
        {Array.from({ length: ticks }, (_, i) => {
          const angle = Math.PI - (i / (ticks - 1)) * Math.PI
          const [cos, sin] = [Math.cos(angle), Math.sin(angle)]
          const on = i < filled
          return (
            <line
              key={i}
              x1={100 + cos * 74}
              y1={104 - sin * 74}
              x2={100 + cos * (on ? 94 : 88)}
              y2={104 - sin * (on ? 94 : 88)}
              // gradasi per garis: url(#gradient) gagal pada garis tegak (kotak batasnya nol lebar)
              style={{ stroke: on ? `color-mix(in oklab, var(--brand) ${(i / (ticks - 1)) * 100}%, var(--accent))` : 'var(--track)' }}
              strokeWidth="3.2"
              strokeLinecap="round"
            />
          )
        })}
      </svg>
      <div className="absolute inset-x-0 bottom-0 grid place-items-center text-center">{children}</div>
    </div>
  )
}

/** Short row of ticks for a share inside a table cell; the number is written beside it. */
export function TickBar({ value, ticks = 14, fill }: { value: number; ticks?: number; fill?: boolean }) {
  const filled = Math.round(Math.max(0, Math.min(1, value)) * ticks)
  return (
    <span aria-hidden="true" className={`h-4 items-end gap-[3px] ${fill ? 'flex w-full justify-between' : 'inline-flex'}`}>
      {Array.from({ length: ticks }, (_, i) => (
        <span key={i} className={`h-full w-[3px] rounded-full ${i < filled ? 'bg-brand' : 'bg-track'}`} />
      ))}
    </span>
  )
}

const HATCH = 'repeating-linear-gradient(135deg, var(--hatch) 0 1.5px, transparent 1.5px 6px)'

/** Daily columns: solid part for correct answers, hatched part for wrong ones. */
export function Columns({ days, label }: { days: { date: string; correct: number; wrong: number }[]; label: (d: string) => string }) {
  const top = Math.max(1, ...days.map((d) => d.correct + d.wrong))
  const ticks = [top, Math.round(top / 2), 0]
  return (
    <div className="flex gap-3" aria-hidden="true">
      <div className="flex h-56 flex-col justify-between pb-6 text-right text-xs text-ink-muted tabular">
        {ticks.map((t) => (
          <span key={t}>{t}</span>
        ))}
      </div>
      <div className="flex h-56 flex-1 items-end gap-[3px] sm:gap-1.5">
        {days.map((d, i) => {
          const total = d.correct + d.wrong
          return (
            <div key={d.date} className="group relative flex h-full min-w-0 flex-1 flex-col justify-end pb-6">
              <div className="flex flex-col overflow-hidden rounded-md" style={{ height: `${(total / top) * 100}%` }}>
                <div className="ring-1 ring-line ring-inset" style={{ flex: d.wrong, background: HATCH }} />
                <div style={{ flex: d.correct, background: 'linear-gradient(to top, var(--brand), var(--accent))' }} />
              </div>
              {total > 0 && (
                <span className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 hidden -translate-x-1/2 rounded-full bg-ink px-2.5 py-1 text-xs whitespace-nowrap text-canvas group-hover:block">
                  {label(d.date)} · benar {d.correct}, salah {d.wrong}
                </span>
              )}
              {i % 7 === days.length % 7 && (
                <span className="absolute bottom-0 left-1/2 -translate-x-1/2 text-xs whitespace-nowrap text-ink-muted">{label(d.date)}</span>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

// Perkiraan kelas berkumpul di 30–90%, jadi skala warna dibentangkan di rentang itu. Arah terang
// gelapnya satu arah per tema (--heat-mid, --heat-high di styles.css). Di luar rentang ikut ujungnya.
export const HEAT_LOW = 0.3
export const HEAT_HIGH = 0.9

/** Cell colour for a share in [0, 1]. */
export const heat = (value: number | null) => {
  if (value === null) return undefined
  const t = Math.max(0, Math.min(1, (value - HEAT_LOW) / (HEAT_HIGH - HEAT_LOW)))
  return t < 0.5
    ? `color-mix(in oklab, var(--heat-mid) ${Math.round(t * 200)}%, var(--track))`
    : `color-mix(in oklab, var(--heat-high) ${Math.round((t - 0.5) * 200)}%, var(--heat-mid))`
}

export function HeatLegend() {
  return (
    <div className="flex items-center gap-2 text-xs text-ink-muted" aria-hidden="true">
      {Math.round(HEAT_LOW * 100)}% ke bawah
      <span className="h-2 w-28 rounded-full" style={{ background: `linear-gradient(90deg, ${heat(HEAT_LOW)}, ${heat((HEAT_LOW + HEAT_HIGH) / 2)}, ${heat(HEAT_HIGH)})` }} />
      {Math.round(HEAT_HIGH * 100)}% ke atas
      <span className="ml-2 size-3 rounded-[4px] ring-1 ring-line ring-inset" style={{ background: HATCH }} />
      belum dilatih
    </div>
  )
}

export { HATCH }
