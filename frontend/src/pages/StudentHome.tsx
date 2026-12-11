import {
  ArrowRight01Icon,
  Book02Icon,
  CheckmarkCircle02Icon,
  Clock01Icon,
  HourglassIcon,
  InformationCircleIcon,
  PauseIcon,
  PlayIcon,
} from '@hugeicons/core-free-icons'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { Card, Disclosure, ErrorNotice, Icon, LevelBadge, Loading, Notice, PageHeader } from '../components/ui'
import { announce } from '../lib/announce'
import { send, useResource, type Skill, type StudentDetail } from '../lib/api'
import { ago, today } from '../lib/format'
import { buttonClass } from '../lib/style'

const NOTE: Partial<Record<StudentDetail['invitation_status'], string>> = {
  done: 'Kuis hari ini selesai. Ajakan berikutnya paling cepat besok.',
  postponed: 'Ajakan ditunda sampai besok.',
  off: 'Ajakan otomatis sedang dihentikan guru.',
  budget: 'Kamu sudah dapat tiga ajakan minggu ini.',
  none: 'Tidak ada ajakan hari ini.',
}

function SkillLink({ studentId, skill, level }: { studentId: string; skill: Skill; level?: boolean }) {
  return (
    <li>
      <Link
        to={`/siswa/${studentId}/latihan/${skill.skill_id}`}
        className="flex h-full items-center gap-3 rounded-inner bg-raised p-4 shadow-lift transition-colors hover:bg-card"
      >
        <span className="min-w-0 flex-1">
          <span className="block font-medium" lang="en">
            {skill.title}
          </span>
          <span className="mt-1 block text-[13px] text-ink-muted">
            {skill.elemen} · {skill.n_correct} dari {skill.n_practice} jawaban benar
          </span>
        </span>
        {level && <LevelBadge level={skill.level} />}
        <Icon icon={ArrowRight01Icon} size={16} className="shrink-0 text-ink-muted" />
      </Link>
    </li>
  )
}

export function Component() {
  const { studentId = '' } = useParams()
  const student = useResource<StudentDetail>(`/v1/students/${studentId}`)
  const [busy, setBusy] = useState(false)
  const back = (
    <nav aria-label="Jejak" className="mb-2 text-[13px] text-ink-muted">
      <Link to="/siswa" className="hover:text-ink">
        Daftar nama
      </Link>{' '}
      ›
    </nav>
  )
  if (!student.data) {
    return (
      <>
        <PageHeader crumb={back} title="Halo" />
        {student.error ? <ErrorNotice error={student.error} onRetry={student.reload} /> : <Loading what="materi kamu" />}
      </>
    )
  }
  const s = student.data
  const act = async (action: 'postpone' | 'resume', said: string) => {
    setBusy(true)
    try {
      await send(`/v1/students/${studentId}/invitation`, 'POST', { action })
      announce(said)
    } catch {
      announce('Gagal disimpan.')
    } finally {
      setBusy(false)
    }
  }
  const practiced = s.skills.filter((k) => k.basis === 'practiced').sort((a, b) => (a.mastery ?? 0) - (b.mastery ?? 0))
  const inv = s.invitation
  const invited = inv ? s.skills.find((k) => k.skill_id === inv.skill_id) : undefined
  const others = practiced.filter((k) => k.practice_items && k.level === 'review' && k !== invited).slice(0, 6)

  let lead
  if (s.invitation_status === 'offered' && inv && invited) {
    const why =
      inv.reason === 'probe'
        ? 'Ini cek acak. Materi ini sudah kamu kuasai, dan sesekali perlu dicek ulang.'
        : `Terakhir kamu latih ${ago(invited.last_practiced_at)}. Dari semua materimu, ini yang paling perlu diulang.`
    lead = (
      <Card tone="well" icon={Book02Icon} title="Ajakan hari ini" subtitle={`${inv.needed} soal, sekitar 2 menit`}>
        <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <p className="text-2xl tracking-[-0.03em] sm:text-3xl" lang="en">
              {invited.title}
            </p>
            <p className="mt-3 max-w-[60ch] text-on-well-muted">
              <strong className="font-medium text-on-well">Mengapa sekarang?</strong> {why}
            </p>
            <ol aria-label={`${inv.answered} dari ${inv.needed} soal dijawab`} className="mt-4 flex gap-1.5">
              {Array.from({ length: inv.needed }, (_, i) => (
                <li key={i} className={`h-1.5 w-10 rounded-full ${i < inv.answered ? 'bg-accent' : 'bg-white/20'}`} />
              ))}
            </ol>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Link to={`/siswa/${studentId}/latihan/${invited.skill_id}`} className={buttonClass('onWell')}>
              <Icon icon={PlayIcon} size={16} />
              {inv.answered ? 'Lanjutkan' : 'Mulai'}
            </Link>
            <button
              type="button"
              disabled={busy}
              onClick={() => act('postpone', 'Ajakan ditunda sampai besok.')}
              className="inline-flex h-11 items-center gap-2 rounded-full px-5 text-on-well hover:bg-white/10"
            >
              <Icon icon={Clock01Icon} size={16} />
              Nanti saja
            </button>
          </div>
        </div>
      </Card>
    )
  } else if (s.invitation_status === 'hold') {
    lead = (
      <Notice
        icon={PauseIcon}
        action={
          <button type="button" disabled={busy} className={buttonClass('primary', 'sm')} onClick={() => act('resume', 'Ajakan aktif lagi.')}>
            <Icon icon={PlayIcon} size={16} />
            Mulai lagi
          </button>
        }
      >
        <p className="font-medium">Ajakan dijeda</p>
        <p className="text-[13px] text-ink-muted">Beberapa jawaban terakhirmu terlalu cepat. Tekan Mulai lagi kalau sudah siap.</p>
      </Notice>
    )
  } else {
    const icon = s.invitation_status === 'done' ? CheckmarkCircle02Icon : s.invitation_status === 'budget' ? HourglassIcon : InformationCircleIcon
    lead = (
      <Notice icon={icon}>
        <p>{NOTE[s.invitation_status] ?? NOTE.none}</p>
      </Notice>
    )
  }

  return (
    <>
      <PageHeader crumb={back} title={`Halo, ${s.display_name}`} subtitle={today()} />
      <div className="grid grid-cols-1 gap-3">
        {lead}
        <Card title="Pilih sendiri" subtitle="Materi lain yang perlu kamu ulang">
          {others.length ? (
            <ul className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
              {others.map((k) => (
                <SkillLink key={k.skill_id} studentId={studentId} skill={k} />
              ))}
            </ul>
          ) : (
            <p className="text-[13px] text-ink-muted">Tidak ada materi lain yang perlu diulang.</p>
          )}
        </Card>
        <Disclosure title={`Semua materi yang pernah kamu latih (${practiced.length})`}>
          <ul className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
            {practiced.map((k) =>
              k.practice_items ? (
                <SkillLink key={k.skill_id} studentId={studentId} skill={k} level />
              ) : (
                <li key={k.skill_id} className="flex items-center gap-3 rounded-inner bg-card p-4">
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium" lang="en">
                      {k.title}
                    </span>
                    <span className="mt-1 block text-[13px] text-ink-muted">Belum ada soal latihan</span>
                  </span>
                  <LevelBadge level={k.level} />
                </li>
              ),
            )}
          </ul>
        </Disclosure>
      </div>
    </>
  )
}
