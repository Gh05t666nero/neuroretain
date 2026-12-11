/* Kelas tombol dan label status, dipakai bersama oleh komponen dan halaman. */
import type { InvitationStatus } from './api'

const BUTTON = {
  primary: 'bg-ink text-canvas hover:opacity-90',
  secondary: 'bg-raised text-ink shadow-lift hover:bg-card',
  quiet: 'text-ink hover:bg-card',
  onWell: 'bg-on-well text-well hover:opacity-90',
}

export function buttonClass(variant: keyof typeof BUTTON = 'secondary', size: 'md' | 'sm' = 'md') {
  const sizing = size === 'md' ? 'h-11 px-5 text-sm' : 'h-9 px-4 text-[13px]'
  return `inline-flex items-center justify-center gap-2 rounded-full font-medium whitespace-nowrap transition-[background-color,opacity] duration-200 disabled:pointer-events-none disabled:opacity-50 ${sizing} ${BUTTON[variant]}`
}

// Selalu tampil di bawah judul atau kolom "Ajakan hari ini", jadi labelnya cukup keadaannya saja.
export const INVITATION_LABEL: Record<InvitationStatus, string> = {
  offered: 'Belum dikerjakan',
  done: 'Selesai',
  postponed: 'Ditunda siswa',
  budget: 'Kuota minggu ini habis',
  hold: 'Dijeda',
  off: 'Dihentikan guru',
  none: 'Tidak ada',
}
