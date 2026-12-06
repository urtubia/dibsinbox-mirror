import { Placeholder } from '@tiptap/extensions'
import { useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { useEffect } from 'react'

export function useRichTextEditor({
  content,
  placeholder,
  onChange,
  onSubmit,
}: {
  content: string
  placeholder: string
  onChange?: (html: string) => void
  onSubmit?: () => void
}) {
  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: false,
        codeBlock: false,
        horizontalRule: false,
        link: { openOnClick: false, autolink: true, defaultProtocol: 'https' },
      }),
      Placeholder.configure({ placeholder }),
    ],
    content,
    editorProps: {
      attributes: {
        class:
          'prose-sm min-h-24 max-h-40 overflow-y-auto px-3 py-2 text-base outline-none md:max-h-80 md:text-sm [&_ol]:list-decimal [&_ol]:pl-5 [&_ul]:list-disc [&_ul]:pl-5 [&_a]:text-primary [&_a]:underline [&_p.is-editor-empty:first-child]:before:pointer-events-none [&_p.is-editor-empty:first-child]:before:float-left [&_p.is-editor-empty:first-child]:before:h-0 [&_p.is-editor-empty:first-child]:before:text-muted-foreground [&_p.is-editor-empty:first-child]:before:content-[attr(data-placeholder)]',
      },
      handleKeyDown: (view, event) => {
        if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
          onSubmit?.()
          return true
        }
        if (event.key === 'Escape') {
          // Leave the editor so single-key shortcuts work again.
          ;(view.dom as HTMLElement).blur()
          return true
        }
        return false
      },
    },
    onUpdate: ({ editor }) => onChange?.(editor.isEmpty ? '' : editor.getHTML()),
  })
  // Keep the placeholder in sync when the mode changes.
  useEffect(() => {
    if (!editor) return
    editor.extensionManager.extensions
      .filter((e) => e.name === 'placeholder')
      .forEach((e) => {
        e.options.placeholder = placeholder
      })
    editor.view.dispatch(editor.state.tr)
  }, [editor, placeholder])
  return editor
}
