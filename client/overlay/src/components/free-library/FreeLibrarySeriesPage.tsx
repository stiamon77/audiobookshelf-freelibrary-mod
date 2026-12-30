'use client'

import { useCardSize } from '@/contexts/CardSizeContext'
import { useLibrary } from '@/contexts/LibraryContext'
import { useSocketEvent } from '@/contexts/SocketContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useCallback, useLayoutEffect } from 'react'
import type { SeriesNode, SeriesPlace } from './api'
import SeriesPath from './SeriesPath'
import SeriesSection, { SeriesBooks } from './SeriesSection'

const itemsOf = (node: SeriesNode): string[] => [...node.items.map(({ id }) => id), ...node.series.flatMap(itemsOf)]

/** The page of a series that has others inside or is inside of one: where it belongs, its books, and the series inside. */
export default function FreeLibrarySeriesPage({ place: { tree, above } }: { place: SeriesPlace }) {
  const t = useTypeSafeTranslations()
  const router = useRouter()
  const { sizeMultiplier } = useCardSize()
  const { library, setItemCount } = useLibrary()

  useLayoutEffect(() => {
    setItemCount(tree.count)
    return () => setItemCount(null)
  }, [setItemCount, tree.count])

  // a book was put on a stop list or deleted
  const handleRemoved = useCallback(
    ({ id }: { id: string }) => {
      if (itemsOf(tree).includes(id)) router.refresh()
    },
    [router, tree]
  )
  useSocketEvent<{ id: string }>('item_removed', handleRemoved)

  return (
    <div className="h-full w-full overflow-y-auto p-4 pb-20 md:p-8" cy-id="freeLibrarySeriesPage">
      <nav aria-label={t('ButtonSeries')} className="mb-5 flex flex-col gap-1">
        {(above.length ? above : [[]]).map((way) => (
          <span key={way.map(({ name }) => name).join('/')} className="flex flex-wrap items-center gap-x-1">
            <Link href={`/library/${library.id}/series`} className="link-underline text-foreground-muted">
              {t('ButtonSeries')}
            </Link>
            <span className="material-symbols text-foreground-subdued text-base rtl:rotate-180" aria-hidden="true">
              chevron_right
            </span>
            <SeriesPath libraryId={library.id} steps={way} className="text-foreground-muted">
              <span className="text-foreground font-semibold" aria-current="page">
                {tree.name}
              </span>
            </SeriesPath>
          </span>
        ))}
      </nav>
      <div className="flex flex-col gap-6" style={{ fontSize: sizeMultiplier + 'rem' }}>
        <SeriesBooks node={tree} />
        {tree.series.map((part) => (
          <SeriesSection key={part.id ?? part.name} node={part} libraryId={library.id} />
        ))}
      </div>
    </div>
  )
}
