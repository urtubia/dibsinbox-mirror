import { useEffect, useRef } from 'react'

export type HotkeyMap = Record<string, (e: KeyboardEvent) => void>

/** True when the key press belongs to something the user is typing in or a menu/dialog. */
export function isTypingTarget(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable) return true
  if (target.closest('[contenteditable=""], [contenteditable="true"], [role="menu"], [role="dialog"], [role="listbox"]'))
    return true
  const tag = target.tagName
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true
  if (tag === 'INPUT') {
    const type = (target as HTMLInputElement).type
    return !['checkbox', 'radio', 'button', 'submit', 'reset'].includes(type)
  }
  return false
}

/**
 * Single-key shortcuts (Gmail style). Keys are `KeyboardEvent.key` values ("j", "?", "/").
 * Ignored while typing, inside menus/dialogs, and when Ctrl/Cmd/Alt is held.
 */
export function useHotkeys(map: HotkeyMap, enabled = true) {
  const latest = useRef(map)
  useEffect(() => {
    latest.current = map
  })
  useEffect(() => {
    if (!enabled) return
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return
      if (isTypingTarget(e.target)) return
      // Some layouts/tools report Shift+/ as "/" with shiftKey rather than "?".
      const key = e.key === '/' && e.shiftKey ? '?' : e.key
      const handler = latest.current[key]
      if (!handler) return
      e.preventDefault()
      handler(e)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [enabled])
}
