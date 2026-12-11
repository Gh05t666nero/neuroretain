import { ChartBarLineIcon, Table01Icon } from '@hugeicons/core-free-icons'
import { useState } from 'react'

import { Icon } from './ui'

/** Toggle between a chart and a table of the same numbers; the table is the accessible twin. */
export function useChartTable() {
  const [table, setTable] = useState(false)
  const toggle = (name: string) => (
    <button
      type="button"
      aria-pressed={table}
      aria-label={table ? `Tampilkan ${name} sebagai grafik` : `Tampilkan ${name} sebagai tabel`}
      title={table ? 'Grafik' : 'Tabel'}
      onClick={() => setTable(!table)}
      className="grid size-10 shrink-0 place-items-center rounded-full bg-raised shadow-lift hover:bg-card"
    >
      <Icon icon={table ? ChartBarLineIcon : Table01Icon} />
    </button>
  )
  return { table, toggle }
}
