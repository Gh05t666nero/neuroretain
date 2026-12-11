/* Komponen dasar: kartu, tombol, angka utama, lencana, meter, dan keadaan memuat/galat.
   Semua warna lewat nama peran di styles.css; status selalu berupa kata dan ikon, warna penguat. */
import { HugeiconsIcon, type IconSvgElement } from '@hugeicons/react'
import {
  Alert02Icon,
  ArrowDown01Icon,
  ArrowRight01Icon,
  ArrowUp01Icon,
  CancelCircleIcon,
  CheckmarkCircle02Icon,
  HourglassIcon,
  PauseIcon,
  RepeatIcon,
} from '@hugeicons/core-free-icons'
import { useEffect, useId, type ReactNode } from 'react'
import { Link } from 'react-router'

import type { ApiError, InvitationStatus, Level } from '../lib/api'
import { buttonClass, INVITATION_LABEL } from '../lib/style'

export function Icon({ icon, size = 18, className }: { icon: IconSvgElement; size?: number; className?: string }) {
  return <HugeiconsIcon icon={icon} size={size} strokeWidth={1.6} aria-hidden="true" className={className} />
}

export function Card({
  title,
  icon,
  subtitle,
  action,
  tone = 'card',
  className = '',
  children,
}: {
  title?: ReactNode
  icon?: IconSvgElement
  subtitle?: ReactNode
  action?: ReactNode
  tone?: 'card' | 'well' | 'tint'
  className?: string
  children: ReactNode
}) {
  const id = useId()
  const toneClass = {
    card: 'bg-card',
    well: 'bg-well text-on-well',
    tint: 'bg-card bg-[radial-gradient(120%_90%_at_100%_0%,color-mix(in_oklab,var(--accent)_28%,transparent),transparent_60%)]',
  }[tone]
  return (
    <section
      aria-labelledby={title ? id : undefined}
      className={`min-w-0 rounded-card p-4 sm:p-5 ${toneClass} ${className}`}
    >
      {title && (
        <header className="mb-4 flex items-start gap-3">
          {icon && (
            <span
              className={`grid size-10 shrink-0 place-items-center rounded-full ${tone === 'well' ? 'bg-white/10' : 'bg-raised shadow-lift'}`}
            >
              <Icon icon={icon} />
            </span>
          )}
          <div className="min-w-0 flex-1 self-center">
            <h2 id={id} className="text-lg leading-6 tracking-[-0.025em]">
              {title}
            </h2>
            {subtitle && (
              <p className={`text-[13px] ${tone === 'well' ? 'text-on-well-muted' : 'text-ink-muted'}`}>{subtitle}</p>
            )}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

/** One headline figure with an optional note, as in a page header or a card. */
export function Stat({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: 'well' }) {
  return (
    <div className="min-w-0">
      <p className={`text-[13px] ${tone === 'well' ? 'text-on-well-muted' : 'text-ink-muted'}`}>{label}</p>
      <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span className="tabular text-3xl leading-tight tracking-[-0.04em] sm:text-4xl">{value}</span>
        {note}
      </p>
    </div>
  )
}

export function PageHeader({
  title,
  subtitle,
  stats,
  actions,
  crumb,
  documentTitle,
}: {
  title: ReactNode
  documentTitle?: string // judul tab bila ``title`` bukan teks biasa
  subtitle?: ReactNode
  stats?: { label: string; value: ReactNode; note?: ReactNode }[]
  actions?: ReactNode
  crumb?: ReactNode
}) {
  const tab = documentTitle ?? (typeof title === 'string' ? title : undefined)
  useEffect(() => {
    if (tab) document.title = `${tab} · neuroretain`
  }, [tab])
  return (
    <div className="flex flex-col gap-6 pt-6 pb-8 lg:flex-row lg:items-end lg:justify-between lg:pt-10 lg:pb-12">
      <div className="min-w-0">
        {crumb}
        <h1 tabIndex={-1} className="text-3xl leading-tight tracking-[-0.025em] outline-none sm:text-4xl">
          {title}
        </h1>
        {subtitle && <p className="mt-1 max-w-[60ch] text-ink-muted">{subtitle}</p>}
      </div>
      {(stats?.length || actions) && (
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center lg:shrink-0">
          {stats?.length ? (
            // Di ponsel angka dibagi rata dalam satu baris, tidak dua-tambah-satu.
            <div className="grid auto-cols-fr grid-flow-col gap-3 sm:auto-cols-max sm:gap-6">
              {stats.map((stat) => (
                <div key={stat.label} className="min-w-0 border-l border-line pl-3 sm:pl-5">
                  <Stat {...stat} />
                </div>
              ))}
            </div>
          ) : null}
          {actions}
        </div>
      )}
    </div>
  )
}

/** Horizontal bar in the brand gradient; the number it shows is always written next to it. */
export function Meter({ value, label, tone = 'brand' }: { value: number; label: string; tone?: 'brand' | 'ink' }) {
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(value * 100)}
      className="h-2 w-full overflow-hidden rounded-full bg-track"
    >
      <div
        className={`h-full rounded-full transition-[width] duration-500 ease-glide ${tone === 'brand' ? 'bg-brand-gradient' : 'bg-ink'}`}
        style={{ width: `${Math.max(2, value * 100)}%` }}
      />
    </div>
  )
}

type BadgeTone = 'neutral' | 'success' | 'danger' | 'warning' | 'brand'
const BADGE: Record<BadgeTone, string> = {
  neutral: 'bg-raised text-ink-muted ring-1 ring-line',
  success: 'bg-success-soft text-success',
  danger: 'bg-danger-soft text-danger',
  warning: 'bg-warning-soft text-warning',
  brand: 'bg-well text-on-well',
}

export function Badge({ tone = 'neutral', icon, wrap, children }: { tone?: BadgeTone; icon?: IconSvgElement; wrap?: boolean; children: ReactNode }) {
  const shape = wrap ? 'min-h-6 rounded-xl py-0.5' : 'h-6 rounded-full whitespace-nowrap'
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 text-xs font-medium tracking-normal ${shape} ${BADGE[tone]}`}>
      {icon && <Icon icon={icon} size={14} />}
      {children}
    </span>
  )
}

export function LevelBadge({ level }: { level: Level | null }) {
  if (level === 'review') return <Badge tone="danger" icon={RepeatIcon}>Perlu diulang</Badge>
  if (level === 'ok') return <Badge tone="success" icon={CheckmarkCircle02Icon}>Dikuasai</Badge>
  if (level === 'insufficient') return <Badge icon={HourglassIcon}>Jawaban belum cukup</Badge>
  return null
}

export function InvitationBadge({ status }: { status: InvitationStatus }) {
  const tone: BadgeTone = { offered: 'brand', done: 'success', postponed: 'neutral', budget: 'neutral', hold: 'warning', off: 'neutral', none: 'neutral' }[status] as BadgeTone
  const icon = status === 'hold' ? PauseIcon : status === 'done' ? CheckmarkCircle02Icon : undefined
  return <Badge tone={tone} icon={icon}>{INVITATION_LABEL[status]}</Badge>
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`animate-pulse rounded-card bg-card ${className}`} />
}

export function Loading({ what }: { what: string }) {
  return (
    <div role="status" className="grid grid-cols-1 gap-3">
      <span className="sr-only">Memuat {what}…</span>
      <Skeleton className="h-28" />
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <Skeleton className="h-64 md:col-span-2" />
        <Skeleton className="h-64" />
      </div>
    </div>
  )
}

export function ErrorNotice({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col gap-3 rounded-card bg-danger-soft p-5 text-danger sm:flex-row sm:items-center">
      <Icon icon={Alert02Icon} size={22} />
      <div className="flex-1">
        <p className="font-medium">{error.message}</p>
        {error.detail && <p className="text-[13px]">{error.detail}</p>}
      </div>
      {onRetry && (
        <button type="button" className={buttonClass('secondary', 'sm')} onClick={onRetry}>
          Coba lagi
        </button>
      )}
    </div>
  )
}

export function Notice({ icon, children, action }: { icon?: IconSvgElement; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 rounded-inner bg-raised p-4 shadow-lift sm:flex-row sm:items-center">
      {icon && <Icon icon={icon} size={20} className="shrink-0 text-ink-muted" />}
      <div className="flex-1">{children}</div>
      {action}
    </div>
  )
}

/** Collapsible section built on <details>, so it works with keyboard and screen readers as is. */
export function Disclosure({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <details className="group rounded-inner bg-raised shadow-lift [&_summary::-webkit-details-marker]:hidden">
      <summary className="flex min-h-12 cursor-pointer items-center justify-between gap-3 rounded-inner px-4 font-medium">
        {title}
        <span aria-hidden="true" className="text-ink-muted transition-transform group-open:rotate-90">›</span>
      </summary>
      <div className="px-4 pb-4">{children}</div>
    </details>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-center gap-2 rounded-inner bg-raised p-4 text-ink-muted shadow-lift">
      <Icon icon={CancelCircleIcon} size={18} />
      {children}
    </p>
  )
}

/** Round arrow link in a card header, to the page that holds the full detail. */
export function CardLink({ to, label, tone }: { to: string; label: string; tone?: 'well' }) {
  return (
    <Link
      to={to}
      aria-label={label}
      title={label}
      className={`grid size-10 shrink-0 place-items-center rounded-full ${tone === 'well' ? 'bg-white/10 hover:bg-white/20' : 'bg-raised shadow-lift hover:bg-card'}`}
    >
      <Icon icon={ArrowRight01Icon} />
    </Link>
  )
}

/** Change against a previous period, in points; arrow and sign carry the meaning, colour helps. */
export function Delta({ value, unit = 'poin' }: { value: number; unit?: string }) {
  const up = value >= 0
  const text = `${up ? '+' : '−'}${Math.abs(value).toLocaleString('id-ID', { maximumFractionDigits: 1 })} ${unit}`
  return (
    <Badge tone={up ? 'success' : 'danger'} icon={up ? ArrowUp01Icon : ArrowDown01Icon} wrap>
      {text}
    </Badge>
  )
}
