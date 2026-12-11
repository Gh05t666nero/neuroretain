/* Ringkasan kelas. Tiap kartu menjawab satu pertanyaan guru dan berujung pada tindakan:
   seberapa dikuasai, seberapa aktif, siapa lemah di elemen apa, apa yang perlu diputuskan,
   siapa yang perlu didatangi, dan bagaimana ajakan hari ini berjalan. */
import {
  Activity01Icon,
  DashboardSquare01Icon,
  GridTableIcon,
  PauseIcon,
  PlayIcon,
  RepeatIcon,
  Target02Icon,
  UserGroupIcon,
} from '@hugeicons/core-free-icons'
import { useState } from 'react'
import { Link } from 'react-router'

import { Columns, HATCH, heat, HeatLegend, TickBar, TickGauge } from '../components/charts'
import { Card, CardLink, Delta, ErrorNotice, Icon, InvitationBadge, Loading, PageHeader } from '../components/ui'
import { useChartTable } from '../components/useChartTable'
import { announce } from '../lib/announce'
import { send, useResource, type ClassSummary, type Decision, type Review, type Skill, type StudentSummary } from '../lib/api'
import { ago, num, pct, share, today } from '../lib/format'
import { buttonClass, INVITATION_LABEL } from '../lib/style'

const shortDay = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short' })
const day = (iso: string) => shortDay.format(new Date(`${iso}T00:00:00`))

function groupBySkill(items: Review['items']) {
  const groups = new Map<number, { skill: Skill; n: number }>()
  for (const item of items) {
    const group = groups.get(item.skill.skill_id) ?? { skill: item.skill, n: 0 }
    group.n += 1
    groups.set(item.skill.skill_id, group)
  }
  return [...groups.values()].sort((a, b) => b.n - a.n || a.skill.title.localeCompare(b.skill.title))
}

function MasteryGauge({ summary }: { summary: ClassSummary }) {
  const ok = summary.students.reduce((sum, s) => sum + s.n_ok, 0)
  const review = summary.students.reduce((sum, s) => sum + s.n_review, 0)
  const value = share(ok, ok + review)
  return (
    <Card icon={Target02Icon} title="Penguasaan kelas" subtitle="Dari semua materi yang sudah dilatih siswa" action={<CardLink to="/guru/siswa" label="Buka daftar siswa" />} className="flex flex-col">
      <TickGauge value={value}>
        <span>
          <span className="tabular block text-5xl tracking-[-0.04em]">{pct(value)}</span>
          <span className="block text-[13px] text-ink-muted">materi dikuasai</span>
        </span>
      </TickGauge>
      <dl className="mt-auto grid grid-cols-2 gap-3 pt-5 text-[13px]">
        <div className="rounded-inner bg-raised px-4 py-3 shadow-lift">
          <dt className="text-ink-muted">Dikuasai</dt>
          <dd className="tabular text-2xl tracking-[-0.03em]">{num(ok)}</dd>
        </div>
        <div className="rounded-inner bg-raised px-4 py-3 shadow-lift">
          <dt className="text-ink-muted">Perlu diulang</dt>
          <dd className="tabular text-2xl tracking-[-0.03em]">{num(review)}</dd>
        </div>
      </dl>
    </Card>
  )
}

function ActivityCard({ days }: { days: ClassSummary['days'] }) {
  const { table, toggle } = useChartTable()
  return (
    <Card
      className="lg:col-span-2"
      icon={Activity01Icon}
      title="Jawaban kelas per hari"
      subtitle="28 hari terakhir"
      action={toggle('jawaban per hari')}
    >
      <div className="mb-4 flex gap-5 text-[13px] text-ink-muted" aria-hidden="true">
        <span className="flex items-center gap-2">
          <span className="size-3 rounded-[4px]" style={{ background: 'linear-gradient(to top, var(--brand), var(--accent))' }} />
          Benar
        </span>
        <span className="flex items-center gap-2">
          <span className="size-3 rounded-[4px] ring-1 ring-line ring-inset" style={{ background: HATCH }} />
          Salah
        </span>
      </div>
      {table ? (
        <div className="max-h-56 overflow-y-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <caption className="sr-only">Jawaban benar dan salah per hari</caption>
            <thead>
              <tr className="text-ink-muted">
                <th scope="col" className="py-2 font-normal">Tanggal</th>
                <th scope="col" className="py-2 text-right font-normal">Benar</th>
                <th scope="col" className="py-2 text-right font-normal">Salah</th>
              </tr>
            </thead>
            <tbody>
              {[...days].reverse().map((d) => (
                <tr key={d.date} className="border-t border-line">
                  <th scope="row" className="py-2 font-normal">{day(d.date)}</th>
                  <td className="tabular py-2 text-right">{d.correct}</td>
                  <td className="tabular py-2 text-right">{d.wrong}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <p className="sr-only">Grafik ini juga tersedia sebagai tabel lewat tombol tabel.</p>
          <Columns days={days} label={day} />
        </>
      )}
    </Card>
  )
}

function MasteryMap({ summary }: { summary: ClassSummary }) {
  const { table, toggle } = useChartTable()
  const mean = (s: ClassSummary['students'][number]) => {
    const values = Object.values(s.elemen).filter((v): v is number => v !== null)
    return values.length ? values.reduce((a, b) => a + b, 0) / values.length : 1
  }
  const students = [...summary.students].sort((a, b) => mean(a) - mean(b))
  const classMean = (name: string) => {
    const values = students.map((s) => s.elemen[name]).filter((v): v is number => v !== null && v !== undefined)
    return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null
  }
  return (
    <Card
      className="lg:col-span-2"
      icon={GridTableIcon}
      title="Peta penguasaan"
      subtitle="Rata-rata peluang benar tiap siswa per elemen. Siswa terlemah di kiri."
      action={toggle('peta penguasaan')}
    >
      {table ? (
        <div className="max-h-80 overflow-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <caption className="sr-only">Rata-rata peluang benar per siswa dan elemen</caption>
            <thead>
              <tr className="text-ink-muted">
                <th scope="col" className="py-2 font-normal">Siswa</th>
                {summary.elemen.map((e) => (
                  <th key={e} scope="col" className="px-2 py-2 text-right font-normal">{e}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {students.map((s) => (
                <tr key={s.student_id} className="border-t border-line">
                  <th scope="row" className="py-2 font-normal">
                    <Link to={`/guru/siswa/${s.student_id}`} className="hover:underline">{s.display_name}</Link>
                  </th>
                  {summary.elemen.map((e) => (
                    <td key={e} className="tabular px-2 py-2 text-right">{s.elemen[e] == null ? '–' : pct(s.elemen[e]!)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div aria-hidden="true">
          <div className="overflow-x-auto pb-1">
            <div
              className="grid min-w-[40rem] gap-[3px]"
              style={{ gridTemplateColumns: `8.5rem repeat(${students.length}, minmax(0, 1fr)) 3.25rem` }}
            >
              <span />
              {students.map((s) => (
                <span key={s.student_id} className="text-center text-[10px] text-ink-muted tabular">
                  {s.display_name.slice(-2)}
                </span>
              ))}
              <span className="text-right text-[11px] leading-tight text-ink-muted">Rata-rata</span>
              {summary.elemen.map((e) => {
                const m = classMean(e)
                return (
                  <div key={e} className="contents">
                    <span className="truncate pr-2 text-[13px] leading-8">{e}</span>
                    {students.map((s) => {
                      const v = s.elemen[e] ?? null
                      return (
                        <Link
                          key={s.student_id}
                          to={`/guru/siswa/${s.student_id}`}
                          tabIndex={-1}
                          title={`${s.display_name} · ${e}: ${v === null ? 'belum dilatih' : pct(v)}`}
                          className="h-8 rounded-[6px] ring-1 ring-transparent transition hover:ring-ink"
                          style={{ background: v === null ? HATCH : heat(v) }}
                        />
                      )
                    })}
                    <span className="tabular text-right text-[13px] leading-8">{m === null ? '–' : pct(m)}</span>
                  </div>
                )
              })}
            </div>
          </div>
          <div className="mt-4">
            <HeatLegend />
          </div>
        </div>
      )}
      {!table && <p className="sr-only">Peta ini juga tersedia sebagai tabel lewat tombol tabel.</p>}
    </Card>
  )
}

function DecisionCard({ review, total, need }: { review: Review; total: number; need: number }) {
  const [busy, setBusy] = useState(false)
  const decided = new Map(review.decisions.map((d) => [d.skill_id, d]))
  const shared = groupBySkill(review.items).filter((g) => g.n >= need)
  const pending = shared.filter((g) => !decided.has(g.skill.skill_id))
  const next = pending[0]
  const decide = async (choice: Decision['decision']) => {
    setBusy(true)
    try {
      await send('/v1/decisions', 'POST', { skill_id: next.skill.skill_id, decision: choice })
      announce(choice === 'review' ? 'Dicatat: diulang di kelas.' : 'Dicatat: tidak diulang.')
    } catch {
      announce('Keputusan gagal disimpan.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card tone="well" icon={RepeatIcon} title="Ulang di kelas?" subtitle={`Materi yang perlu diulang oleh ${need} siswa atau lebih`} className="flex flex-col">
      {next ? (
        <div className="flex flex-1 flex-col rounded-inner bg-white/5 p-5">
          <div className="mb-4 h-2 rounded-full bg-[repeating-linear-gradient(135deg,var(--accent)_0_2px,transparent_2px_7px)]" aria-hidden="true" />
          <p className="text-xl leading-snug tracking-[-0.02em]" lang="en">
            {next.skill.title}
          </p>
          <p className="mt-2 text-[13px] text-on-well-muted">
            {next.n} dari {total} siswa perlu mengulang · {next.skill.elemen}
          </p>
          <div className="mt-auto flex flex-wrap gap-2 pt-5">
            <button type="button" disabled={busy} className={buttonClass('onWell', 'sm')} onClick={() => decide('review')}>
              Ya, ulang 5 menit
            </button>
            <button type="button" disabled={busy} className="h-9 rounded-full px-4 text-[13px] text-on-well hover:bg-white/10" onClick={() => decide('skip')}>
              Tidak perlu diulang
            </button>
          </div>
        </div>
      ) : (
        <p className="text-on-well-muted">{shared.length ? 'Semua materi sudah Anda putuskan.' : `Belum ada materi yang perlu diulang oleh ${need} siswa atau lebih.`}</p>
      )}
      {shared.length > 1 && (
        <ul className="mt-4 grid grid-cols-1 gap-1 text-[13px]">
          {shared.filter((g) => g !== next).map((g) => {
            const d = decided.get(g.skill.skill_id)
            return (
              <li key={g.skill.skill_id} className="flex items-center justify-between gap-3">
                <span className="truncate text-on-well-muted" lang="en">{g.skill.title}</span>
                <span className="shrink-0">{d ? (d.decision === 'review' ? 'Akan diulang' : 'Tidak diulang') : 'Belum diputuskan'}</span>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}

function AttentionTable({ students }: { students: StudentSummary[] }) {
  const rows = [...students]
    .sort((a, b) => Number(b.guard === 'hold') - Number(a.guard === 'hold') || b.n_review_skills - a.n_review_skills)
    .slice(0, 6)
  return (
    <section aria-labelledby="perhatian" className="min-w-0 rounded-card bg-card lg:col-span-2">
      <header className="flex items-center gap-3 p-4 sm:p-5">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-raised shadow-lift">
          <Icon icon={UserGroupIcon} />
        </span>
        <h2 id="perhatian" className="flex-1 text-lg tracking-[-0.025em]">Perlu perhatian</h2>
        <Link to="/guru/siswa" className={buttonClass('secondary', 'sm')}>
          Semua siswa
        </Link>
      </header>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <caption className="sr-only">Enam siswa dengan materi perlu diulang terbanyak</caption>
          <thead>
            <tr className="text-[13px] text-ink-muted">
              <th scope="col" className="py-2.5 pr-3 pl-5 font-normal">Siswa</th>
              <th scope="col" className="px-3 py-2.5 font-normal">Materi perlu diulang</th>
              <th scope="col" className="hidden px-3 py-2.5 font-normal md:table-cell">Jawaban benar</th>
              <th scope="col" className="hidden px-3 py-2.5 font-normal sm:table-cell">Ajakan hari ini</th>
              <th scope="col" className="hidden py-2.5 pr-5 pl-3 text-right font-normal sm:table-cell">Terakhir aktif</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => {
              const correct = share(s.n_correct, s.n_interactions)
              return (
                <tr key={s.student_id} className="border-t border-line transition-colors hover:bg-raised/70">
                  <td className="py-3 pr-3 pl-5">
                    <Link to={`/guru/siswa/${s.student_id}`} className="font-medium hover:underline">{s.display_name}</Link>
                  </td>
                  <td className="tabular px-3 py-3">{s.n_review_skills}</td>
                  <td className="hidden px-3 py-3 md:table-cell">
                    <span className="flex items-center gap-2">
                      <TickBar value={correct} />
                      <span className="tabular text-[13px]">{pct(correct)}</span>
                    </span>
                  </td>
                  <td className="hidden px-3 py-3 sm:table-cell"><InvitationBadge status={s.invitation_status} /></td>
                  <td className="hidden py-3 pr-5 pl-3 text-right text-[13px] text-ink-muted sm:table-cell">{ago(s.last_interaction_at)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function InvitationsCard({ students, on }: { students: StudentSummary[]; on: boolean }) {
  const [busy, setBusy] = useState(false)
  const total = students.length
  const count = (...statuses: StudentSummary['invitation_status'][]) => students.filter((s) => statuses.includes(s.invitation_status)).length
  const rows: [string, number][] = [
    [INVITATION_LABEL.offered, count('offered')],
    [INVITATION_LABEL.done, count('done')],
    [INVITATION_LABEL.postponed, count('postponed')],
    [INVITATION_LABEL.hold, count('hold')],
    ['Tidak ada ajakan', count('budget', 'none', 'off')],
  ]
  const held = students.filter((s) => s.guard === 'hold')
  const toggle = async () => {
    setBusy(true)
    try {
      await send('/v1/settings', 'PUT', { invitations: !on })
      announce(on ? 'Ajakan otomatis dihentikan.' : 'Ajakan otomatis aktif.')
    } catch {
      announce('Pengaturan gagal disimpan.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card
      icon={DashboardSquare01Icon}
      title="Ajakan hari ini"
      subtitle={on ? 'Tiap siswa maksimal 1 per hari dan 3 per minggu' : 'Dihentikan. Siswa masih bisa berlatih sendiri.'}
      action={
        <button
          type="button"
          disabled={busy}
          onClick={toggle}
          aria-label={on ? 'Hentikan ajakan otomatis' : 'Aktifkan ajakan otomatis'}
          title={on ? 'Hentikan ajakan otomatis' : 'Aktifkan ajakan otomatis'}
          className={`grid size-10 shrink-0 place-items-center rounded-full shadow-lift ${on ? 'bg-raised hover:bg-card' : 'bg-ink text-canvas'}`}
        >
          <Icon icon={on ? PauseIcon : PlayIcon} />
        </button>
      }
    >
      <ul className="grid grid-cols-1 gap-4">
        {rows.map(([label, n]) => (
          <li key={label}>
            <div className="mb-1.5 flex justify-between text-[13px]">
              <span>{label}</span>
              <span className="tabular">{n}</span>
            </div>
            <TickBar value={share(n, total)} ticks={36} fill />
          </li>
        ))}
      </ul>
      {held.length > 0 && (
        <p className="mt-4 text-[13px] text-ink-muted">
          Dijeda:{' '}
          {held.map((s, i) => (
            <span key={s.student_id}>
              {i > 0 && ', '}
              <Link to={`/guru/siswa/${s.student_id}`} className="text-ink underline underline-offset-4">{s.display_name}</Link>
            </span>
          ))}
        </p>
      )}
    </Card>
  )
}

export function Component() {
  const review = useResource<Review>('/v1/review')
  const roster = useResource<{ items: StudentSummary[] }>('/v1/students')
  const summary = useResource<ClassSummary>('/v1/class')
  const error = review.error ?? roster.error ?? summary.error

  if (!review.data || !roster.data || !summary.data) {
    return (
      <>
        <PageHeader title="Ringkasan kelas" subtitle={today()} />
        {error ? (
          <ErrorNotice error={error} onRetry={() => { review.reload(); roster.reload(); summary.reload() }} />
        ) : (
          <Loading what="ringkasan kelas" />
        )}
      </>
    )
  }

  const students = roster.data.items
  const total = students.length
  const need = Math.max(1, Math.ceil(review.data.rule.escalate_share * total - 1e-9))
  const shared = groupBySkill(review.data.items).filter((g) => g.n >= need)
  const week = (from: number, to?: number) => {
    const days = summary.data!.days.slice(from, to)
    const right = days.reduce((sum, d) => sum + d.correct, 0)
    const all = days.reduce((sum, d) => sum + d.correct + d.wrong, 0)
    return all ? right / all : null
  }
  const now = week(-7)
  const before = week(-14, -7)

  return (
    <>
      <PageHeader
        title="Ringkasan kelas"
        subtitle={today()}
        stats={[
          {
            label: 'Jawaban benar, 7 hari terakhir',
            value: now === null ? '–' : pct(now),
            note: now !== null && before !== null ? <Delta value={Math.round((now - before) * 1000) / 10} unit="poin dari pekan lalu" /> : undefined,
          },
          { label: 'Perlu diulang di kelas', value: shared.length, note: <span className="text-[13px] text-ink-muted">materi</span> },
          { label: 'Ajakan dijeda', value: students.filter((s) => s.guard === 'hold').length, note: <span className="text-[13px] text-ink-muted">siswa</span> },
        ]}
        actions={
          <Link to="/guru/siswa" className={buttonClass('secondary')}>
            <Icon icon={UserGroupIcon} size={16} />
            Semua siswa
          </Link>
        }
      />
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <MasteryGauge summary={summary.data} />
        <ActivityCard days={summary.data.days} />
        <MasteryMap summary={summary.data} />
        <DecisionCard review={review.data} total={total} need={need} />
        <AttentionTable students={students} />
        <InvitationsCard students={students} on={review.data.invitations} />
      </div>
    </>
  )
}
