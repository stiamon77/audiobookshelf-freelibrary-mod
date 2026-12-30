'use client'

import type { Series } from '@/types/api'
import type { ReactNode } from 'react'
import { useItemInfo } from './itemInfo'
import SeriesPath from './SeriesPath'

interface FreeLibrarySeriesLineProps {
  itemId: string
  libraryId: string
  series: Pick<Series, 'id' | 'name'>[]
  /** the line of Audiobookshelf, for all other books */
  children: ReactNode
}

/** Under the title of a book: its series put into each other, from the outermost one to the one the book stands in. */
export default function FreeLibrarySeriesLine({ itemId, libraryId, series, children }: FreeLibrarySeriesLineProps) {
  const { info } = useItemInfo(itemId)
  const paths = info?.series ?? []
  // series that somebody added by hand are not in the catalog: then the usual line tells more
  const known = new Set(paths.flatMap(({ names }) => names))
  if (!paths.some(({ names }) => names.length > 1) || series.some(({ name }) => !known.has(name))) return children
  const ids = new Map(series.map(({ id, name }) => [name, id]))
  return (
    <div cy-id="freeLibrarySeriesLine" className="text-foreground-muted text-lg">
      {paths.map(({ names, num }) => (
        <SeriesPath key={names.join('/')} libraryId={libraryId} steps={names.map((name) => ({ id: ids.get(name), name }))}>
          {num !== null && <span>#{num}</span>}
        </SeriesPath>
      ))}
    </div>
  )
}
