'use client'

import TruncatingTooltipText from '@/components/ui/TruncatingTooltipText'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { LibraryItem } from '@/types/api'
import type { WhyHere } from './api'

/** What the module says of a card on its own shelves: whose likeness it is, or what is new about it. */
const noteOf = (item: LibraryItem) => (item as LibraryItem & { freeLibrary?: WhyHere }).freeLibrary

/** "like Gobseck", "by the author of Gobseck": the main reason the book is here */
function useReason(note?: WhyHere) {
  const t = useTypeSafeTranslations()
  const title = note?.like ?? note?.name
  if (note?.why === 'top') return t('FreeLibraryLike_top')
  if (!title) return null
  if (note?.why === 'author') return t('FreeLibraryLike_author', { title })
  if (note?.why === 'genre') return t('FreeLibraryLike_genre', { title })
  return t('FreeLibraryLike', { title })
}

/** Under the title and the author */
export default function FreeLibraryWhy({ libraryItem }: { libraryItem: LibraryItem }) {
  const reason = useReason(noteOf(libraryItem))
  if (!reason) return null
  return (
    <div cy-id="freeLibraryLike" className="min-w-0 text-yellow-400" style={{ fontSize: '0.8em' }}>
      <TruncatingTooltipText lazy text={reason} position="bottom" />
    </div>
  )
}

/** On the cover: what is new. Where only covers are shown, also what the book is like. */
export function FreeLibraryWhyMark({ libraryItem, bare }: { libraryItem: LibraryItem; bare: boolean }) {
  const t = useTypeSafeTranslations()
  const note = noteOf(libraryItem)
  const reason = useReason(note)
  const text = note?.fresh ? t(`FreeLibraryFresh_${note.fresh}`) : bare ? reason : null
  if (!text) return null
  return (
    <span
      cy-id="freeLibraryFresh"
      title={text}
      className="pointer-events-none absolute inset-s-[0.375em] top-[0.375em] z-20 max-w-[calc(100%-0.75em)] truncate rounded-full bg-yellow-400 font-semibold text-black shadow-sm"
      style={{ fontSize: '0.75em', lineHeight: '1.6em', padding: '0 0.7em' }}
    >
      {text}
    </span>
  )
}
