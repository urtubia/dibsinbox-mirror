import '@testing-library/jest-dom/vitest'

// jsdom has no layout; ProseMirror (Tiptap) asks for rects while handling input.
const emptyRects = () =>
  Object.assign([], { item: () => null }) as unknown as DOMRectList
if (!Range.prototype.getClientRects) {
  Range.prototype.getClientRects = emptyRects
  Range.prototype.getBoundingClientRect = () => new DOMRect()
}
if (!(Text.prototype as unknown as Element).getClientRects) {
  Object.assign(Text.prototype, { getClientRects: emptyRects })
}
if (!document.elementFromPoint) document.elementFromPoint = () => null
