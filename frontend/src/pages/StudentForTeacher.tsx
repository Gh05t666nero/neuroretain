import { Activity01Icon, Analytics01Icon, GridTableIcon, CancelCircleIcon, CheckmarkCircle02Icon, RepeatIcon, Target02Icon } from '@hugeicons/core-free-icons'
import { Link, useParams } from 'react-router'

import { TickBar, TickGauge } from '../components/charts'
import {
  Card,
  Disclosure,
  Empty,
  ErrorNotice,
  Icon,
  Loading,
  Meter,
  PageHeader,
} from '../components/ui'
import { useResource, type Skill, type StudentDetail } from '../lib/api'
import { ago, num, pct, stamp } from '../lib/format'
import { INVITATION_LABEL } from '../lib/style'

const ELEMEN = ['Bilangan', 'Aljabar', 'Pengukuran', 'Geometri', 'Analisis Data dan Peluang'] // urutan Fase D
const FIRST = 6 // materi yang langsung tampil; sisanya di balik "materi lain"
const HISTORY = 10

function SkillRow({ skill }: { skill: Skill }) {
  return (
    <li className="flex flex-col rounded-inner bg-raised p-4 shadow-lift">
      <p className="font-medium" lang="en">
        {skill.title}
      </p>
      <p className="mt-1 text-[13px] text-ink-muted">
        {skill.elemen} · {skill.n_correct} dari {skill.n_practice} jawaban benar · dilatih {ago(skill.last_practiced_at)}
      </p>
      {skill.mastery !== null && (
        <div className="mt-auto flex items-center gap-3 pt-3">
          <Meter value={skill.mastery} label={`Peluang benar ${pct(skill.mastery)}`} />
          <span className="tabular shrink-0 text-[13px] text-ink-muted">peluang benar {pct(skill.mastery)}</span>
        </div>
      )}
    </li>
  )
}

function SkillGrid({ skills }: { skills: Skill[] }) {
  return (
    <ul className="grid grid-cols-1 gap-2 md:grid-cols-2">
      {skills.map((k) => (
        <SkillRow key={k.skill_id} skill={k} />
      ))}
    </ul>
  )
}

export function Component() {
  const { studentId = '' } = useParams()
  const student = useResource<StudentDetail>(`/v1/students/${studentId}`)
  const crumb = (
    <nav aria-label="Jejak" className="mb-2 text-[13px] text-ink-muted">
      <Link to="/guru/siswa" className="hover:text-ink">
        Siswa
      </Link>{' '}
      ›
    </nav>
  )
  if (!student.data) {
    return (
      <>
        <PageHeader crumb={crumb} title="Siswa" />
        {student.error ? <ErrorNotice error={student.error} onRetry={student.reload} /> : <Loading what="data siswa" />}
      </>
    )
  }
  const s = student.data
  const practiced = s.skills.filter((k) => k.basis === 'practiced').sort((a, b) => (a.mastery ?? 0) - (b.mastery ?? 0))
  const of = (level: Skill['level']) => practiced.filter((k) => k.level === level)
  const review = of('review')
  const titles = new Map(s.skills.map((k) => [k.skill_id, k.title]))
  const invited = s.invitation && s.skills.find((k) => k.skill_id === s.invitation!.skill_id)
  const groups = new Map<string, Skill[]>()
  for (const k of practiced) groups.set(k.elemen, [...(groups.get(k.elemen) ?? []), k])
  const byElemen = ELEMEN.filter((e) => groups.has(e)).map((e) => [e, groups.get(e)!] as const)

  return (
    <>
      <PageHeader
        crumb={crumb}
        documentTitle={s.display_name}
        title={s.display_name}
        subtitle={`Terakhir aktif ${ago(s.last_interaction_at)}`}
        stats={[
          { label: 'Materi perlu diulang', value: review.length, note: <span className="text-[13px] text-ink-muted">dari {practiced.length}</span> },
          {
            label: 'Jawaban benar',
            value: pct(s.n_interactions ? s.n_correct / s.n_interactions : 0),
            note: <span className="text-[13px] text-ink-muted">dari {num(s.n_interactions)} jawaban</span>,
          },
        ]}
      />
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <Card icon={GridTableIcon} title="Per elemen" subtitle="Rata-rata peluang benar pada materi yang pernah dilatih" className="lg:col-span-3">
          <ul className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-5">
            {byElemen.map(([name, skills]) => {
              const mean = skills.reduce((sum, k) => sum + (k.mastery ?? 0), 0) / skills.length
              const weak = skills.filter((k) => k.level === 'review').length
              return (
                <li key={name} className="rounded-inner bg-raised p-4 shadow-lift">
                  <p className="truncate text-[13px] text-ink-muted">{name}</p>
                  <p className="tabular mt-1 text-3xl tracking-[-0.04em]">{pct(mean)}</p>
                  <div className="mt-3">
                    <TickBar value={mean} ticks={20} fill />
                  </div>
                  <p className="mt-2 text-xs text-ink-muted">
                    {weak ? `${weak} dari ${skills.length} materi perlu diulang` : `${skills.length} materi, semua dikuasai`}
                  </p>
                </li>
              )
            })}
          </ul>
        </Card>
        <Card icon={RepeatIcon} title="Materi perlu diulang" subtitle="Dari peluang benar terendah" className="lg:col-span-2">
          {review.length ? <SkillGrid skills={review.slice(0, FIRST)} /> : <Empty>Tidak ada skill yang perlu diulang.</Empty>}
          <div className="mt-3 grid grid-cols-1 gap-2">
            {review.length > FIRST && (
              <Disclosure title={`${review.length - FIRST} materi lain perlu diulang`}>
                <SkillGrid skills={review.slice(FIRST)} />
              </Disclosure>
            )}
            {of('ok').length > 0 && (
              <Disclosure title={`Dikuasai (${of('ok').length})`}>
                <SkillGrid skills={of('ok')} />
              </Disclosure>
            )}
            {of('insufficient').length > 0 && (
              <Disclosure title={`Jawaban belum cukup (${of('insufficient').length})`}>
                <p className="mb-2 text-[13px] text-ink-muted">Kurang dari {s.min_practice} jawaban, jadi belum dinilai.</p>
                <SkillGrid skills={of('insufficient')} />
              </Disclosure>
            )}
          </div>
        </Card>

        {/* Di ponsel ajakan dan keterlibatan tampil lebih dulu, sebelum daftar skill yang panjang. */}
        <div className="order-first grid grid-cols-1 gap-3 lg:order-none lg:grid-rows-[auto_1fr]">
          <Card tone="well" icon={Target02Icon} title="Ajakan hari ini">
            {s.invitation && invited ? (
              <>
                <p className="text-xl tracking-[-0.02em]" lang="en">
                  {invited.title}
                </p>
                <p className="mt-1 text-[13px] text-on-well-muted">
                  {s.invitation.reason === 'probe' ? 'Dipilih acak untuk cek ulang' : 'Dipilih karena peluang benarnya terendah'} · {s.invitation.answered} dari{' '}
                  {s.invitation.needed} soal dikerjakan
                </p>
              </>
            ) : (
              <p className="text-on-well-muted">{INVITATION_LABEL[s.invitation_status]}</p>
            )}
          </Card>
          <Card icon={Analytics01Icon} title="Keterlibatan" subtitle="Dinilai dari kecepatan menjawab" className="flex flex-col">
            <div className="grid flex-1 place-items-center">
              <TickGauge value={s.engagement}>
                <span>
                  <span className="tabular block text-4xl tracking-[-0.04em]">{pct(s.engagement)}</span>
                  <span className="block text-xs text-ink-muted">jawaban tidak asal tebak</span>
                </span>
              </TickGauge>
            </div>
            <dl className="grid grid-cols-2 gap-3 pt-4 text-[13px]">
              <div className="rounded-inner bg-raised px-4 py-3 shadow-lift">
                <dt className="text-ink-muted">Ajakan terlewat</dt>
                <dd className="tabular text-2xl tracking-[-0.03em]">{pct(s.expired_share)}</dd>
              </div>
              <div className="rounded-inner bg-raised px-4 py-3 shadow-lift">
                <dt className="text-ink-muted">Ajakan otomatis</dt>
                <dd className="text-2xl tracking-[-0.03em]">{s.guard === 'hold' ? 'Dijeda' : 'Berjalan'}</dd>
              </div>
            </dl>
          </Card>
        </div>

        <Card icon={Activity01Icon} title="Jawaban terbaru" className="lg:col-span-3">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <caption className="sr-only">{HISTORY} jawaban terbaru</caption>
              <thead>
                <tr className="text-[13px] text-ink-muted">
                  <th scope="col" className="py-2 pr-3 font-normal">Hasil</th>
                  <th scope="col" className="px-3 py-2 font-normal">Materi</th>
                  <th scope="col" className="hidden py-2 pl-3 text-right font-normal sm:table-cell">Waktu</th>
                </tr>
              </thead>
              <tbody>
                {s.history.slice(0, HISTORY).map((a, i) => (
                  <tr key={`${a.end_time}-${i}`} className="border-t border-line">
                    <td className="py-2.5 pr-3">
                      <span className={`inline-flex items-center gap-1.5 text-[13px] font-medium ${a.correct ? 'text-success' : 'text-danger'}`}>
                        <Icon icon={a.correct ? CheckmarkCircle02Icon : CancelCircleIcon} size={16} />
                        {a.correct ? 'Benar' : 'Salah'}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-[13px]" lang="en">
                      {a.skill_ids.map((id) => titles.get(id)).join('; ')}
                    </td>
                    <td className="tabular hidden py-2.5 pl-3 text-right text-[13px] whitespace-nowrap text-ink-muted sm:table-cell">{stamp(a.end_time)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  )
}
