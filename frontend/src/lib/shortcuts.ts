/** Shown in the "?" overlay; the handlers live where the actions do. */
export const SHORTCUT_GROUPS: { title: string; items: { keys: string[]; label: string }[] }[] = [
  {
    title: 'Conversation list',
    items: [
      { keys: ['j'], label: 'Next conversation' },
      { keys: ['k'], label: 'Previous conversation' },
      { keys: ['Enter', 'o'], label: 'Open conversation' },
      { keys: ['/'], label: 'Search' },
    ],
  },
  {
    title: 'Open conversation',
    items: [
      { keys: ['a'], label: 'Assign to me' },
      { keys: ['r'], label: 'Reply' },
      { keys: ['n'], label: 'Add a note' },
      { keys: ['c'], label: 'Close' },
      { keys: ['Esc'], label: 'Leave the editor' },
    ],
  },
  {
    title: 'Anywhere',
    items: [
      { keys: ['?'], label: 'Show keyboard shortcuts' },
      { keys: ['⌘', 'Enter'], label: 'Send (in the editor)' },
    ],
  },
]
