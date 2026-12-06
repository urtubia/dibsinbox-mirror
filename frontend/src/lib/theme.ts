import { useCallback, useSyncExternalStore } from 'react'

/**
 * Colour theme, chosen per device: light, dark, or "system" (follow the OS).
 *
 * index.html applies the stored choice before the first paint (no flash of the wrong theme);
 * keep the storage key and class names in sync with the inline script there.
 */
export type ThemeChoice = 'light' | 'dark' | 'system'

export const THEME_KEY = 'theme'
const DARK_QUERY = '(prefers-color-scheme: dark)'
const THEME_COLORS = { light: '#E85E00', dark: '#1c1c1c' }

const listeners = new Set<() => void>()

function isChoice(v: unknown): v is ThemeChoice {
  return v === 'light' || v === 'dark' || v === 'system'
}

export function getThemeChoice(): ThemeChoice {
  try {
    const v = localStorage.getItem(THEME_KEY)
    return isChoice(v) ? v : 'system'
  } catch {
    return 'system'
  }
}

function systemPrefersDark() {
  return typeof window.matchMedia === 'function' && window.matchMedia(DARK_QUERY).matches
}

export function resolveTheme(choice: ThemeChoice): 'light' | 'dark' {
  if (choice === 'system') return systemPrefersDark() ? 'dark' : 'light'
  return choice
}

/** Put the resolved theme on <html>: the `dark` class, `color-scheme`, and the browser bar colour. */
export function applyTheme(choice: ThemeChoice = getThemeChoice()) {
  const theme = resolveTheme(choice)
  const root = document.documentElement
  root.classList.toggle('dark', theme === 'dark')
  root.style.colorScheme = theme
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', THEME_COLORS[theme])
}

export function setThemeChoice(choice: ThemeChoice) {
  try {
    if (choice === 'system') localStorage.removeItem(THEME_KEY)
    else localStorage.setItem(THEME_KEY, choice)
  } catch {
    // Storage unavailable (private mode): still apply for this page.
  }
  applyTheme(choice)
  listeners.forEach((l) => l())
}

/** Follow OS changes while the choice is "system", and choices made in other tabs. */
export function watchTheme(): () => void {
  const media = typeof window.matchMedia === 'function' ? window.matchMedia(DARK_QUERY) : null
  const onMedia = () => {
    if (getThemeChoice() !== 'system') return
    applyTheme('system')
    listeners.forEach((l) => l())
  }
  const onStorage = (e: StorageEvent) => {
    if (e.key !== THEME_KEY && e.key !== null) return
    applyTheme()
    listeners.forEach((l) => l())
  }
  media?.addEventListener('change', onMedia)
  window.addEventListener('storage', onStorage)
  return () => {
    media?.removeEventListener('change', onMedia)
    window.removeEventListener('storage', onStorage)
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** The stored choice and a setter. */
export function useTheme(): [ThemeChoice, (choice: ThemeChoice) => void] {
  const choice = useSyncExternalStore(subscribe, getThemeChoice, () => 'system' as ThemeChoice)
  const set = useCallback((c: ThemeChoice) => setThemeChoice(c), [])
  return [choice, set]
}

/** The theme actually shown ("system" resolved against the OS setting). */
export function useResolvedTheme(): 'light' | 'dark' {
  return useSyncExternalStore(
    subscribe,
    () => resolveTheme(getThemeChoice()),
    () => 'light' as const,
  )
}
