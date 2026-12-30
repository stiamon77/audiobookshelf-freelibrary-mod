'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import Link from 'next/link'
import { useCallback, useState } from 'react'
import { useFreeLibrary } from './activity'
import { addUploaded, type UploadedBook } from './api'

interface Uploaded {
  library: string
  state: 'adding' | 'added' | 'later'
  items: { item: string; title: string }[]
}

/** The upload form of the module's library: Audiobookshelf does not watch its folder, so the module adds what was uploaded. */
export function useFreeLibraryUpload(libraryId: string) {
  const ours = !!useFreeLibrary(libraryId)
  const [uploaded, setUploaded] = useState<Uploaded | null>(null)
  const add = useCallback(
    async (books: UploadedBook[]) => {
      if (!ours || !books.length) return
      setUploaded({ library: libraryId, state: 'adding', items: [] })
      const answer = await addUploaded(libraryId, books).catch(() => null)
      setUploaded({ library: libraryId, state: answer?.done ? 'added' : 'later', items: answer?.items ?? [] })
    },
    [libraryId, ours]
  )
  return { ours, uploaded: uploaded?.library === libraryId ? uploaded : null, add }
}

const ICONS = { adding: 'hourglass_top', added: 'check_circle', later: 'schedule' }

/** What becomes of one's own book in this library, and then that it has arrived. */
export default function FreeLibraryUploadNote({
  libraryId,
  upload: { ours, uploaded }
}: {
  libraryId: string
  upload: ReturnType<typeof useFreeLibraryUpload>
}) {
  const t = useTypeSafeTranslations()
  if (!ours) return null
  return (
    <div cy-id="freeLibraryUpload" role="status" className="border-border flex items-start gap-2 rounded-md border px-3 py-2">
      <span className={`material-symbols text-xl ${uploaded?.state === 'added' ? 'text-success' : 'text-foreground-muted'}`} aria-hidden="true">
        {uploaded ? ICONS[uploaded.state] : 'info'}
      </span>
      <p className="min-w-0 flex-1 break-words">
        {t(
          !uploaded
            ? 'FreeLibraryUploadHelp'
            : uploaded.state === 'adding'
              ? 'FreeLibraryUploadAdding'
              : uploaded.state === 'added'
                ? 'FreeLibraryUploadAdded'
                : 'FreeLibraryUploadLater'
        )}
        {uploaded?.items.map(({ item, title }, i) => (
          <span key={item}>
            {i ? ', ' : ' '}
            <Link href={`/library/${libraryId}/item/${item}`} className="underline">
              {title}
            </Link>
          </span>
        ))}
      </p>
    </div>
  )
}
