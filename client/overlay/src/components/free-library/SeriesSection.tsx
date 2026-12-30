'use client'

import SelectableShelfMediaCard from '@/components/widgets/media-card/SelectableShelfMediaCard'
import { useLibrary } from '@/contexts/LibraryContext'
import { useUser } from '@/contexts/UserContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { BookshelfView } from '@/types/api'
import Link from 'next/link'
import { useId, useState } from 'react'
import type { SeriesNode } from './api'

/** The books of a series, in rows. */
export function SeriesBooks({ node }: { node: SeriesNode }) {
  const { showSubtitles } = useLibrary()
  const { serverSettings, ereaderDevices } = useUser()
  if (!node.items.length) return null
  return (
    <div className="-ms-2e gap-y-4e flex flex-wrap">
      {node.items.map((libraryItem, entityIndex) => (
        <div key={libraryItem.id} className="mx-2e shrink-0">
          <SelectableShelfMediaCard
            scopeId={`free-library-${node.id ?? node.name}`}
            libraryItem={libraryItem}
            cardType="book"
            bookshelfView={BookshelfView.DETAIL}
            dateFormat={serverSettings?.dateFormat ?? 'MM/dd/yyyy'}
            timeFormat={serverSettings?.timeFormat ?? 'HH:mm'}
            ereaderDevices={ereaderDevices}
            showSubtitles={showSubtitles}
            shelfEntities={node.items}
            entityIndex={entityIndex}
          />
        </div>
      ))}
    </div>
  )
}

/** A series with its heading, its books and the series inside; it folds. */
export default function SeriesSection({ node, libraryId }: { node: SeriesNode; libraryId: string }) {
  const t = useTypeSafeTranslations()
  const [open, setOpen] = useState(true)
  const id = useId()
  return (
    <section cy-id="freeLibrarySeries" className="min-w-0">
      <h2 className="mb-2 flex min-h-11 flex-wrap items-center gap-x-2 md:min-h-8">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          aria-label={node.name}
          onClick={() => setOpen(!open)}
          className="hover:bg-primary-hover -ms-2 flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-md md:h-8 md:w-8"
        >
          <span className="material-symbols text-2xl" aria-hidden="true">
            {open ? 'expand_more' : 'chevron_right'}
          </span>
        </button>
        {node.id ? (
          <Link href={`/library/${libraryId}/series/${node.id}`} className="link-underline text-lg font-semibold">
            {node.name}
          </Link>
        ) : (
          <span className="text-lg font-semibold">{node.name}</span>
        )}
        <span className="text-foreground-muted text-sm">{t('FreeLibraryBooksCount', { count: node.count })}</span>
      </h2>
      {open && (
        <div id={id} className="border-border ms-1 flex flex-col gap-4 border-s ps-3 md:ms-2 md:ps-6">
          <SeriesBooks node={node} />
          {node.series.map((part) => (
            <SeriesSection key={part.id ?? part.name} node={part} libraryId={libraryId} />
          ))}
        </div>
      )}
    </section>
  )
}
