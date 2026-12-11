/* Kerangka halaman: bilah atas dengan navigasi berbentuk pil, laci untuk ponsel, dan isi. */
import {
  Book02Icon,
  Cancel01Icon,
  DashboardSquare01Icon,
  Menu01Icon,
  Moon02Icon,
  Sun03Icon,
  UserGroupIcon,
  Analytics01Icon,
} from '@hugeicons/core-free-icons'
import type { IconSvgElement } from '@hugeicons/react'
import { useEffect, useRef } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'

import { setTheme, useTheme } from '../lib/theme'
import { Icon } from './ui'

const NAV: { to: string; label: string; icon: IconSvgElement; end?: boolean }[] = [
  { to: '/guru', label: 'Ringkasan', icon: DashboardSquare01Icon, end: true },
  { to: '/guru/siswa', label: 'Siswa', icon: UserGroupIcon },
  { to: '/siswa', label: 'Latihan siswa', icon: Book02Icon },
  { to: '/model', label: 'Tentang model', icon: Analytics01Icon },
]

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5 rounded-full text-xl tracking-[-0.03em]">
      <svg viewBox="0 0 32 32" className="size-8" aria-hidden="true">
        <rect width="32" height="32" rx="9" fill="var(--well)" />
        <path
          d="M8 22V10.5a.5.5 0 0 1 .85-.35L16 17l7.15-6.85a.5.5 0 0 1 .85.35V22"
          fill="none"
          stroke="var(--accent)"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      neuroretain
    </Link>
  )
}

function ThemeToggle() {
  const theme = useTheme()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button
      type="button"
      onClick={() => setTheme(next)}
      aria-label={next === 'dark' ? 'Ganti ke mode gelap' : 'Ganti ke mode terang'}
      className="grid size-10 place-items-center rounded-full hover:bg-raised"
    >
      <Icon icon={theme === 'dark' ? Sun03Icon : Moon02Icon} />
    </button>
  )
}

const pill = ({ isActive }: { isActive: boolean }) =>
  `inline-flex h-9 items-center rounded-full px-3.5 text-[13px] transition-colors duration-200 ${
    isActive ? 'bg-raised font-medium shadow-lift' : 'text-ink-muted hover:text-ink'
  }`

export function Shell() {
  const drawer = useRef<HTMLDialogElement>(null)
  const location = useLocation()
  const first = useRef(true)

  // Pindah halaman: tutup laci, gulung ke atas, dan pindahkan fokus ke judul halaman baru.
  useEffect(() => {
    drawer.current?.close()
    if (first.current) {
      first.current = false
      return
    }
    window.scrollTo(0, 0)
    requestAnimationFrame(() => document.querySelector<HTMLElement>('main h1')?.focus({ preventScroll: true }))
  }, [location.pathname])

  return (
    <div className="mx-auto flex min-h-dvh max-w-[1440px] flex-col px-4 sm:px-6 lg:px-8">
      <a
        href="#main"
        className="sr-only z-50 rounded-full bg-ink px-4 py-2 text-canvas focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Lewati ke isi
      </a>
      <header className="flex h-[72px] items-center gap-4">
        <button
          type="button"
          className="grid size-10 place-items-center rounded-full bg-card lg:hidden"
          aria-label="Buka menu"
          onClick={() => drawer.current?.showModal()}
        >
          <Icon icon={Menu01Icon} />
        </button>
        <Brand />
        <nav aria-label="Utama" className="ml-6 hidden lg:block">
          <ul className="flex items-center gap-1 rounded-full bg-card p-1">
            {NAV.map((item) => (
              <li key={item.to}>
                <NavLink to={item.to} end={item.end} className={pill}>
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <div className="flex items-center rounded-full bg-card p-1">
            <ThemeToggle />
          </div>
          <span className="hidden h-12 items-center gap-2 rounded-full bg-card py-1 pr-4 pl-1 text-[13px] sm:flex">
            <span aria-hidden="true" className="grid size-10 place-items-center rounded-full bg-well font-medium text-on-well">
              7A
            </span>
            Kelas 7A
          </span>
        </div>
      </header>

      <dialog
        ref={drawer}
        aria-label="Menu"
        className="m-0 h-dvh max-h-none w-80 max-w-[85vw] bg-canvas p-4 text-ink shadow-float backdrop:bg-black/40"
        onClick={(event) => event.target === drawer.current && drawer.current.close()}
      >
        <div className="mb-6 flex items-center justify-between">
          <Brand />
          <button
            type="button"
            className="grid size-10 place-items-center rounded-full bg-card"
            aria-label="Tutup menu"
            onClick={() => drawer.current?.close()}
          >
            <Icon icon={Cancel01Icon} />
          </button>
        </div>
        <nav aria-label="Utama, ponsel">
          <ul className="grid grid-cols-1 gap-1">
            {NAV.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `flex h-12 items-center gap-3 rounded-inner px-3 ${isActive ? 'bg-card font-medium' : 'text-ink-muted'}`
                  }
                >
                  <Icon icon={item.icon} />
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </dialog>

      <main id="main" tabIndex={-1} className="flex-1 pb-16 outline-none">
        {/* Satu gerak masuk per halaman, bukan per kartu. */}
        <div key={location.pathname} className="animate-rise">
          <Outlet />
        </div>
      </main>
      <p id="status" role="status" aria-live="polite" className="sr-only" />
    </div>
  )
}
