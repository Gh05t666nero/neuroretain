/* Format angka dan waktu dalam bahasa Indonesia. */

const percent = new Intl.NumberFormat('id-ID', { style: 'percent', maximumFractionDigits: 0 })
const integer = new Intl.NumberFormat('id-ID')
const decimal3 = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 3, maximumFractionDigits: 3 })
const relative = new Intl.RelativeTimeFormat('id-ID', { numeric: 'auto' })
const longDate = new Intl.DateTimeFormat('id-ID', { dateStyle: 'long' })
const dateTime = new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'short' })

/** Percent rounded down, so 49.6% never reads as the 50% threshold. */
export const pct = (value: number) => percent.format(Math.floor(value * 100 + 1e-9) / 100)
export const num = (value: number) => integer.format(value)
export const metric = (value: number) => decimal3.format(value)
export const longDay = (iso: string) => longDate.format(new Date(iso))
export const stamp = (iso: string) => dateTime.format(new Date(iso))

/** Relative time such as "3 hari yang lalu"; ``now`` is injectable for tests. */
export function ago(iso: string | null, now = Date.now()): string {
  if (!iso) return 'belum pernah'
  const seconds = (new Date(iso).getTime() - now) / 1000
  for (const [unit, size] of [
    ['day', 86400],
    ['hour', 3600],
    ['minute', 60],
  ] as const) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit)
  }
  return 'baru saja'
}

/** Share of a whole as a fraction in [0, 1]; 0 when the whole is empty. */
export const share = (part: number, whole: number) => (whole > 0 ? Math.min(1, part / whole) : 0)

const weekday = new Intl.DateTimeFormat('id-ID', { weekday: 'long', day: 'numeric', month: 'long' })
/** Today's date as shown under a page title, e.g. "Kamis, 11 Desember". */
export const today = (now = new Date()) => weekday.format(now)
