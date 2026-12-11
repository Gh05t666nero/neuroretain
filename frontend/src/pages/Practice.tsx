import { CancelCircleIcon, CheckmarkCircle02Icon, InformationCircleIcon } from '@hugeicons/core-free-icons'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'

import { announce } from '../lib/announce'
import { Card, ErrorNotice, Icon, LevelBadge, Loading, Meter, Notice, PageHeader } from '../components/ui'
import { buttonClass } from '../lib/style'
import { ApiError, request, send, useResource, type PracticeItem, type PracticeResult, type StudentDetail } from '../lib/api'
import { ago, pct } from '../lib/format'

const RAPID = 'Dijawab dalam kurang dari 3 detik, jadi tidak dihitung.'

type Phase =
  | { name: 'loading' }
  | { name: 'question'; item: PracticeItem }
  | { name: 'answered'; item: PracticeItem; result: PracticeResult }
  | { name: 'error'; error: ApiError; item?: PracticeItem }

export function Component() {
  const { studentId = '', skillId = '' } = useParams()
  const student = useResource<StudentDetail>(`/v1/students/${studentId}`)
  const [phase, setPhase] = useState<Phase>({ name: 'loading' })
  const [choice, setChoice] = useState<number | null>(null)
  const [hint, setHint] = useState(false)
  const [sending, setSending] = useState(false)
  const [before, setBefore] = useState<number | null>()
  const question = useRef<HTMLDivElement>(null)
  const ticket = useRef(0) // hanya jawaban permintaan terakhir yang dipakai
  const url = `/v1/students/${studentId}/practice`

  // Soal diminta langsung, tidak lewat cache: tiap permintaan menyajikan soal baru di server.
  const fetchItem = useCallback(
    (focus: boolean) => {
      const mine = ++ticket.current
      request<PracticeItem>(`${url}?skill_id=${skillId}`).then(
        (item) => {
          if (mine !== ticket.current) return
          setPhase({ name: 'question', item })
          if (focus) requestAnimationFrame(() => question.current?.focus())
        },
        (error: ApiError) => mine === ticket.current && setPhase({ name: 'error', error }),
      )
    },
    [url, skillId],
  )
  useEffect(() => fetchItem(false), [fetchItem])
  const serve = (focus: boolean) => {
    setPhase({ name: 'loading' })
    setChoice(null)
    setHint(false)
    fetchItem(focus)
  }

  const skill = student.data?.skills.find((k) => String(k.skill_id) === skillId)
  // Peluang benar sebelum latihan, diingat sekali, untuk mengabarkan bila naik.
  if (skill && before === undefined) setBefore(skill.mastery)

  const check = async () => {
    if (phase.name !== 'question') return
    if (choice === null) {
      setHint(true)
      return
    }
    setSending(true)
    try {
      const result = await send<PracticeResult>(url, 'POST', { problem_id: phase.item.problem_id, selected_option: choice })
      setPhase({ name: 'answered', item: phase.item, result })
      announce((result.correct ? 'Benar.' : 'Salah. Jawaban yang benar ditandai.') + (result.rapid ? ` ${RAPID}` : ''))
    } catch (error) {
      setPhase({ name: 'error', error: error as ApiError, item: phase.item })
    } finally {
      setSending(false)
    }
  }

  const home = `/siswa/${studentId}`
  const back = (
    <nav aria-label="Jejak" className="mb-2 text-[13px] text-ink-muted">
      <Link to={home} className="hover:text-ink">
        {student.data?.display_name ?? 'Kembali'}
      </Link>{' '}
      ›
    </nav>
  )
  if (!student.data) {
    return (
      <>
        <PageHeader crumb={back} title="Latihan" />
        {student.error ? <ErrorNotice error={student.error} onRetry={student.reload} /> : <Loading what="soal" />}
      </>
    )
  }
  if (!skill) {
    return <PageHeader crumb={back} title="Materi tidak ditemukan" />
  }

  const inv = student.data.invitation
  const invited = inv && inv.skill_id === skill.skill_id && inv.status !== 'postponed' ? inv : null
  const item = phase.name === 'question' || phase.name === 'answered' ? phase.item : phase.name === 'error' ? phase.item : undefined
  const result = phase.name === 'answered' ? phase.result : undefined
  const rose = result && !result.rapid && skill.mastery !== null && before != null && skill.mastery > before

  let body
  if (phase.name === 'error' && phase.error.status === 404) {
    body = (
      <Notice icon={InformationCircleIcon} action={<Link to={home} className={buttonClass('primary', 'sm')}>Pilih materi lain</Link>}>
        Belum ada soal latihan untuk materi ini.
      </Notice>
    )
  } else if (!item) {
    body = phase.name === 'error' ? <ErrorNotice error={phase.error} onRetry={() => serve(true)} /> : <Loading what="soal" />
  } else {
    body = (
      <Card>
        <div ref={question} id="soal" tabIndex={-1} lang="en" className="prose-question text-base leading-7 outline-none sm:text-lg"
          // Isi soal sudah dibersihkan server: hanya tag dari daftar izin, tanpa atribut dan skrip.
          dangerouslySetInnerHTML={{ __html: item.body_html }}
        />
        <fieldset className="mt-5" disabled={phase.name === 'answered' || sending}>
          <legend className="sr-only">Pilih satu jawaban</legend>
          <div className="grid grid-cols-1 gap-2">
            {item.options.map((option, i) => {
              const right = result && i === result.correct_option
              const wrong = result && i === result.selected_option && !result.correct
              return (
                <label
                  key={i}
                  className={`flex min-h-14 cursor-pointer items-center gap-3 rounded-inner px-4 py-3 shadow-lift transition-colors has-[:checked]:ring-2 has-[:checked]:ring-brand has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-brand ${
                    right ? 'bg-success-soft' : wrong ? 'bg-danger-soft' : 'bg-raised hover:bg-card'
                  }`}
                >
                  <input
                    type="radio"
                    name="opsi"
                    checked={choice === i}
                    onChange={() => {
                      setChoice(i)
                      setHint(false)
                    }}
                    className="size-4 accent-[var(--brand)]"
                  />
                  <span className="flex-1" lang="en" dangerouslySetInnerHTML={{ __html: option }} />
                  {right && (
                    <span className="flex items-center gap-1 text-[13px] font-medium text-success">
                      <Icon icon={CheckmarkCircle02Icon} size={16} /> Jawaban benar
                    </span>
                  )}
                  {wrong && (
                    <span className="flex items-center gap-1 text-[13px] font-medium text-danger">
                      <Icon icon={CancelCircleIcon} size={16} /> Pilihanmu
                    </span>
                  )}
                </label>
              )
            })}
          </div>
        </fieldset>
        {hint && (
          <p role="alert" className="mt-3 text-[13px] text-danger">
            Pilih satu jawaban dulu.
          </p>
        )}
        {phase.name === 'error' && <div className="mt-3"><ErrorNotice error={phase.error} onRetry={() => serve(true)} /></div>}
        {result && (
          <div className="mt-4 grid gap-2">
            <p className={`flex items-center gap-2 font-medium ${result.correct ? 'text-success' : 'text-danger'}`}>
              <Icon icon={result.correct ? CheckmarkCircle02Icon : CancelCircleIcon} size={20} />
              {result.correct ? 'Benar.' : 'Salah. Jawaban yang benar ditandai.'}
            </p>
            {result.rapid && <Notice icon={InformationCircleIcon}>{RAPID}</Notice>}
            {rose && <p className="text-[13px] text-ink-muted">Peluang benarmu naik menjadi {pct(skill.mastery!)}.</p>}
          </div>
        )}
        <div className="mt-5 flex flex-wrap items-center gap-2">
          {phase.name === 'answered' ? (
            <>
              <button type="button" className={buttonClass('primary')} onClick={() => serve(true)}>
                Soal berikutnya
              </button>
              <Link to={home} className={buttonClass('quiet')}>
                Selesai
              </Link>
            </>
          ) : (
            <>
              <button type="button" disabled={sending || phase.name === 'loading'} className={buttonClass('primary')} onClick={check}>
                Periksa jawaban
              </button>
              <button type="button" disabled={sending} className={buttonClass('quiet')} onClick={() => serve(true)}>
                Lewati
              </button>
            </>
          )}
        </div>
        {item.repeated && <p className="mt-4 text-xs text-ink-muted">Semua soal materi ini sudah pernah kamu jawab, jadi soal diulang.</p>}
        <p className="mt-2 text-xs text-ink-muted">{item.attribution}</p>
      </Card>
    )
  }

  return (
    <>
      <PageHeader crumb={back} title={<span lang="en">{skill.title}</span>} documentTitle={`Latihan: ${skill.title}`} subtitle={skill.elemen} />
      <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-3">
        <div className="lg:col-span-2">{body}</div>
        <Card title="Tentang materi ini" action={<LevelBadge level={skill.level} />}>
          <dl className="grid grid-cols-1 gap-3 text-[13px]">
            {invited && (
              <div>
                <dt className="text-ink-muted">Ajakan hari ini</dt>
                <dd className="mt-1.5 flex items-center gap-3">
                  <span className="flex gap-1.5" aria-hidden="true">
                    {Array.from({ length: invited.needed }, (_, i) => (
                      <span key={i} className={`h-1.5 w-8 rounded-full ${i < invited.answered ? 'bg-brand' : 'bg-track'}`} />
                    ))}
                  </span>
                  {Math.min(invited.answered, invited.needed)} dari {invited.needed} soal dikerjakan
                </dd>
              </div>
            )}
            <div className="flex justify-between gap-3">
              <dt className="text-ink-muted">Jawaban benar</dt>
              <dd>
                {skill.n_correct} dari {skill.n_practice}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-ink-muted">Terakhir dilatih</dt>
              <dd>{ago(skill.last_practiced_at)}</dd>
            </div>
            {skill.mastery !== null && (
              <div>
                <dt className="flex justify-between text-ink-muted">
                  Peluang benar <span className="tabular text-ink">{pct(skill.mastery)}</span>
                </dt>
                <dd className="mt-1.5">
                  <Meter value={skill.mastery} label={`Peluang benar ${pct(skill.mastery)}`} />
                </dd>
              </div>
            )}
          </dl>
        </Card>
      </div>
    </>
  )
}
