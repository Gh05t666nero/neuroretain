import { ArrowDown01Icon, ArrowLeft01Icon, ArrowRight01Icon, ArrowUpDownIcon, Search01Icon } from '@hugeicons/core-free-icons'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'

import { TickBar } from '../components/charts'
import { Card, ErrorNotice, Icon, InvitationBadge, Loading, PageHeader } from '../components/ui'
import { useResource, type StudentSummary } from '../lib/api'
import { ago, pct, share } from '../lib/format'

const PAGE = 10
type Filter = 'all' | 'review' | 'hold' | 'offered'
const FILTERS: { key: Filter; label: string; test: (s: StudentSummary) => boolean }[] = [
  { key: 'all', label: 'Semua', test: () => true },
  { key: 'review', label: 'Perlu mengulang', test: (s) => s.n_review_skills > 0 },
  { key: 'offered', label: 'Ajakan belum dikerjakan', test: (s) => s.invitation_status === 'offered' },
  { key: 'hold', label: 'Ajakan dijeda', test: (s) => s.guard === 'hold' },
]

type Column = 'name' | 'review' | 'correct' | 'active'
const SORT: Record<Column, (s: StudentSummary) => number | string> = {
  name: (s) => s.display_name,
  review: (s) => s.n_review_skills,
  correct: (s) => share(s.n_correct, s.n_interactions),
  active: (s) => Date.parse(s.last_interaction_at),
}

function SortHeader({
  column,
  label,
  sort,
  onSort,
  className = '',
}: {
  column: Column
  label: string
  sort: { column: Column; descending: boolean }
  onSort: (column: Column) => void
  className?: string
}) {
  const active = sort.column === column
  return (
    <th
      scope="col"
      aria-sort={active ? (sort.descending ? 'descending' : 'ascending') : undefined}
      className={`px-3 py-3 text-left text-[13px] font-normal text-ink-muted first:pl-5 ${className}`}
    >
      <button type="button" onClick={() => onSort(column)} className={`inline-flex items-center gap-1 rounded hover:text-ink ${active ? 'text-ink' : ''}`}>
        {label}
        <Icon icon={active ? ArrowDown01Icon : ArrowUpDownIcon} size={14} className={active && !sort.descending ? 'rotate-180' : ''} />
      </button>
    </th>
  )
}

export function Component() {
  const roster = useResource<{ items: StudentSummary[] }>('/v1/students')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [sort, setSort] = useState<{ column: Column; descending: boolean }>({ column: 'review', descending: true })
  const [page, setPage] = useState(0)

  const rows = useMemo(() => {
    const items = roster.data?.items ?? []
    const test = FILTERS.find((f) => f.key === filter)!.test
    const q = query.trim().toLowerCase()
    const key = SORT[sort.column]
    return items
      .filter((s) => test(s) && s.display_name.toLowerCase().includes(q))
      .sort((a, b) => {
        const [x, y] = [key(a), key(b)]
        const order = typeof x === 'string' ? x.localeCompare(y as string) : x - (y as number)
        return (sort.descending ? -order : order) || a.display_name.localeCompare(b.display_name)
      })
  }, [roster.data, query, filter, sort])

  const pages = Math.max(1, Math.ceil(rows.length / PAGE))
  const current = Math.min(page, pages - 1)
  const shown = rows.slice(current * PAGE, current * PAGE + PAGE)
  const onSort = (column: Column) => {
    setSort((s) => ({ column, descending: s.column === column ? !s.descending : column !== 'name' }))
    setPage(0)
  }

  const items = roster.data?.items ?? []
  return (
    <>
      <PageHeader
        title="Siswa"
        stats={
          roster.data
            ? [
                { label: 'Siswa', value: items.length },
                { label: 'Perlu mengulang', value: items.filter((s) => s.n_review_skills > 0).length, note: <span className="text-[13px] text-ink-muted">siswa</span> },
              ]
            : undefined
        }
      />
      {!roster.data ? (
        roster.error ? <ErrorNotice error={roster.error} onRetry={roster.reload} /> : <Loading what="daftar siswa" />
      ) : (
        <Card className="!p-0">
          <div className="flex flex-col gap-3 p-4 sm:p-5 lg:flex-row lg:items-center lg:justify-between">
            <label className="flex h-11 w-full items-center gap-2 rounded-full bg-raised px-4 shadow-lift lg:max-w-xs">
              <Icon icon={Search01Icon} size={16} className="text-ink-muted" />
              <span className="sr-only">Cari siswa</span>
              <input
                type="search"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  setPage(0)
                }}
                placeholder="Cari siswa"
                autoComplete="off"
                className="w-full bg-transparent outline-none placeholder:text-ink-muted"
              />
            </label>
            <div role="group" aria-label="Saring siswa" className="flex flex-wrap gap-1.5">
              {FILTERS.map((f) => (
                <button
                  key={f.key}
                  type="button"
                  aria-pressed={filter === f.key}
                  onClick={() => {
                    setFilter(f.key)
                    setPage(0)
                  }}
                  className={`h-9 rounded-full px-3.5 text-[13px] transition-colors ${
                    filter === f.key ? 'bg-ink text-canvas' : 'bg-raised text-ink-muted shadow-lift hover:text-ink'
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[34rem] border-collapse">
              <caption className="sr-only">
                Siswa, diurutkan menurut {{ name: 'nama', review: 'materi perlu diulang', correct: 'jawaban benar', active: 'terakhir aktif' }[sort.column]}
              </caption>
              <thead>
                <tr>
                  <SortHeader column="name" label="Siswa" sort={sort} onSort={onSort} />
                  <SortHeader column="review" label="Materi perlu diulang" sort={sort} onSort={onSort} />
                  <SortHeader column="correct" label="Jawaban benar" sort={sort} onSort={onSort} className="hidden md:table-cell" />
                  <SortHeader column="active" label="Terakhir aktif" sort={sort} onSort={onSort} className="hidden sm:table-cell" />
                  <th scope="col" className="px-3 py-3 pr-5 text-left text-[13px] font-normal text-ink-muted">
                    Ajakan hari ini
                  </th>
                </tr>
              </thead>
              <tbody>
                {shown.map((s) => {
                  const correct = share(s.n_correct, s.n_interactions)
                  return (
                    <tr key={s.student_id} className="border-t border-line transition-colors hover:bg-raised/70">
                      <td className="py-3 pr-3 pl-5">
                        <Link to={`/guru/siswa/${s.student_id}`} className="font-medium hover:underline">
                          {s.display_name}
                        </Link>
                      </td>
                      <td className="tabular px-3 py-3">{s.n_review_skills || 'Tidak ada'}</td>
                      <td className="hidden px-3 py-3 md:table-cell">
                        <span className="flex items-center gap-2">
                          <TickBar value={correct} />
                          <span className="tabular text-[13px]">
                            {pct(correct)} <span className="text-ink-muted">dari {s.n_interactions}</span>
                          </span>
                        </span>
                      </td>
                      <td className="hidden px-3 py-3 text-ink-muted sm:table-cell">{ago(s.last_interaction_at)}</td>
                      <td className="px-3 py-3 pr-5">
                        <InvitationBadge status={s.invitation_status} />
                      </td>
                    </tr>
                  )
                })}
                {!shown.length && (
                  <tr>
                    <td colSpan={5} className="px-5 py-8 text-center text-ink-muted">
                      Tidak ada siswa yang cocok. Ubah pencarian atau saringan.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <nav aria-label="Halaman tabel" className="flex items-center justify-between border-t border-line px-5 py-4">
            <p className="text-[13px] text-ink-muted" aria-live="polite">
              Halaman {current + 1} dari {pages}, {rows.length} siswa
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                aria-label="Halaman sebelumnya"
                disabled={current === 0}
                onClick={() => setPage(current - 1)}
                className="grid size-10 place-items-center rounded-full bg-raised shadow-lift disabled:opacity-40"
              >
                <Icon icon={ArrowLeft01Icon} size={16} />
              </button>
              <button
                type="button"
                aria-label="Halaman berikutnya"
                disabled={current >= pages - 1}
                onClick={() => setPage(current + 1)}
                className="grid size-10 place-items-center rounded-full bg-raised shadow-lift disabled:opacity-40"
              >
                <Icon icon={ArrowRight01Icon} size={16} />
              </button>
            </div>
          </nav>
        </Card>
      )}
    </>
  )
}
