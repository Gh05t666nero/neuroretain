import { useSyncExternalStore } from 'react'

export type Theme = 'light' | 'dark'
const KEY = 'neuroretain-theme'
const listeners = new Set<() => void>()

const current = (): Theme => (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light')

/** Switch theme, remember it, and cross-fade when the browser and the user allow motion. */
export function setTheme(theme: Theme) {
  const apply = () => {
    document.documentElement.dataset.theme = theme
    listeners.forEach((listener) => listener())
  }
  try {
    localStorage.setItem(KEY, theme)
  } catch {
    // penyimpanan diblokir: tema tetap berganti untuk sesi ini
  }
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches
  if (document.startViewTransition && !still) document.startViewTransition(apply)
  else apply()
}

export function useTheme(): Theme {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    current,
  )
}
