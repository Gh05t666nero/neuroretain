import { ArrowRight01Icon, Book02Icon, DashboardSquare01Icon } from '@hugeicons/core-free-icons'
import type { IconSvgElement } from '@hugeicons/react'
import { Link } from 'react-router'

import { Icon, PageHeader } from '../components/ui'

function Role({ to, icon, title, text, well }: { to: string; icon: IconSvgElement; title: string; text: string; well?: boolean }) {
  return (
    <Link
      to={to}
      className={`group flex min-h-56 animate-rise flex-col justify-between rounded-card p-6 transition-shadow hover:shadow-float ${
        well ? 'bg-well text-on-well' : 'bg-card'
      }`}
    >
      <span className={`grid size-12 place-items-center rounded-full ${well ? 'bg-white/10' : 'bg-raised shadow-lift'}`}>
        <Icon icon={icon} size={22} />
      </span>
      <span>
        <span className="block text-2xl tracking-[-0.03em]">{title}</span>
        <span className={`mt-1 block max-w-[42ch] ${well ? 'text-on-well-muted' : 'text-ink-muted'}`}>{text}</span>
      </span>
      <span className="flex items-center gap-2 text-[13px] font-medium">
        Buka
        <Icon icon={ArrowRight01Icon} size={16} className="transition-transform group-hover:translate-x-1" />
      </span>
    </Link>
  )
}

export function Component() {
  return (
    <>
      <PageHeader title="Siapa perlu mengulang apa?" />
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Role
          to="/guru"
          icon={DashboardSquare01Icon}
          title="Saya guru"
          text="Ringkasan kelas 7A dan daftar siswa."
          well
        />
        <Role
          to="/siswa"
          icon={Book02Icon}
          title="Saya siswa"
          text="Ajakan latihan hari ini dan soal per materi."
        />
      </div>
    </>
  )
}
