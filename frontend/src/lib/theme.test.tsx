import { act, renderHook } from '@testing-library/react'

import { applyTheme, getThemeChoice, setThemeChoice, useResolvedTheme, useTheme, watchTheme } from '@/lib/theme'

let osDark = false
const mediaListeners = new Set<() => void>()

beforeEach(() => {
  osDark = false
  mediaListeners.clear()
  localStorage.clear()
  document.documentElement.className = ''
  document.head.innerHTML = '<meta name="theme-color" content="#E85E00">'
  window.matchMedia = ((query: string) => ({
    get matches() {
      return query.includes('dark') && osDark
    },
    addEventListener: (_: string, l: () => void) => mediaListeners.add(l),
    removeEventListener: (_: string, l: () => void) => mediaListeners.delete(l),
  })) as unknown as typeof window.matchMedia
})

const isDark = () => document.documentElement.classList.contains('dark')
const themeColor = () => document.querySelector('meta[name="theme-color"]')!.getAttribute('content')

test('defaults to following the system', () => {
  expect(getThemeChoice()).toBe('system')
  applyTheme()
  expect(isDark()).toBe(false)
  osDark = true
  applyTheme()
  expect(isDark()).toBe(true)
  expect(document.documentElement.style.colorScheme).toBe('dark')
  expect(themeColor()).toBe('#1c1c1c')
})

test('an explicit choice wins over the system and is remembered', () => {
  osDark = true
  setThemeChoice('light')
  expect(isDark()).toBe(false)
  expect(localStorage.getItem('theme')).toBe('light')
  expect(themeColor()).toBe('#E85E00')

  setThemeChoice('dark')
  expect(isDark()).toBe(true)

  setThemeChoice('system')
  expect(localStorage.getItem('theme')).toBeNull()
  expect(isDark()).toBe(true)
})

test('ignores junk in storage', () => {
  localStorage.setItem('theme', 'neon')
  expect(getThemeChoice()).toBe('system')
})

test('Auto follows the system live; an explicit choice does not', () => {
  const stop = watchTheme()
  const { result } = renderHook(() => useResolvedTheme())
  expect(result.current).toBe('light')

  osDark = true
  act(() => mediaListeners.forEach((l) => l()))
  expect(isDark()).toBe(true)
  expect(result.current).toBe('dark')

  act(() => setThemeChoice('light'))
  osDark = false
  act(() => mediaListeners.forEach((l) => l()))
  osDark = true
  act(() => mediaListeners.forEach((l) => l()))
  expect(isDark()).toBe(false)
  stop()
})

test('useTheme reads and sets the choice', () => {
  const { result } = renderHook(() => useTheme())
  expect(result.current[0]).toBe('system')
  act(() => result.current[1]('dark'))
  expect(result.current[0]).toBe('dark')
  expect(isDark()).toBe(true)
})
