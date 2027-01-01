'use client'

import ItemSlider from '@/components/widgets/ItemSlider'
import SelectableShelfMediaCard from '@/components/widgets/media-card/SelectableShelfMediaCard'
import { useLibrary } from '@/contexts/LibraryContext'
import { useUser } from '@/contexts/UserContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { BookshelfView, type LibraryItem } from '@/types/api'
import { useEffect, useState } from 'react'
import { useFreeLibrary } from './activity'
import { getSimilar } from './api'

/** On the page of a book: books like it. The row comes when it is ready and takes no place if there are none. */
export default function FreeLibrarySimilar({ itemId, libraryId }: { itemId: string; libraryId: string }) {
  const t = useTypeSafeTranslations()
  const { showSubtitles } = useLibrary()
  const { serverSettings, ereaderDevices } = useUser()
  const ours = useFreeLibrary(libraryId) !== null
  const [found, setFound] = useState<{ of: string; books: LibraryItem[] } | null>(null)
  useEffect(() => {
    if (!ours) return
    let stale = false
    getSimilar(itemId)
      .then((books) => !stale && setFound({ of: itemId, books }))
      .catch(() => {}) // a module without this, or it is busy
    return () => {
      stale = true
    }
  }, [itemId, ours])
  const books = found?.of === itemId ? found.books : []
  if (!books.length) return null
  return (
    <div cy-id="freeLibrarySimilar" className="-mx-4e min-w-0">
      <ItemSlider title={t('FreeLibrarySimilar')} bleed={false}>
        {books.map((libraryItem, entityIndex) => (
          <div key={libraryItem.id} className="mx-2e shrink-0">
            <SelectableShelfMediaCard
              scopeId="free-library-similar"
              libraryItem={libraryItem}
              cardType="book"
              bookshelfView={BookshelfView.DETAIL}
              dateFormat={serverSettings?.dateFormat ?? 'MM/dd/yyyy'}
              timeFormat={serverSettings?.timeFormat ?? 'HH:mm'}
              ereaderDevices={ereaderDevices}
              showSubtitles={showSubtitles}
              shelfEntities={books}
              entityIndex={entityIndex}
            />
          </div>
        ))}
      </ItemSlider>
    </div>
  )
}
