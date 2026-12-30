import type { DropdownItem } from '@/components/ui/Dropdown'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { EntityType } from '@/types/api'
import { useMemo } from 'react'
import { useFreeLibrary } from './activity'
import { getShelf, type RatingSort } from './api'

const PREFIX = 'freeLibrary.'
const LABELS = { community: 'FreeLibrarySortCommunity', book: 'FreeLibrarySortBook', voice: 'FreeLibrarySortVoice' } as const

export const isRatingSort = (sort?: string | null) => !!sort?.startsWith(PREFIX)

/** Sorting by ratings, below the stock ways. The chosen one is there from the start: otherwise it would be reset before the module answers. */
export function useRatingSorts(libraryId: string, entityType: EntityType, current: string): DropdownItem[] {
  const t = useTypeSafeTranslations()
  const sorts = useFreeLibrary(libraryId)?.sorts
  return useMemo(() => {
    const chosen = isRatingSort(current) ? [current.slice(PREFIX.length) as RatingSort] : []
    const known: RatingSort[] = sorts ?? chosen
    // an author has no voice of his own
    return known
      .filter((sort) => LABELS[sort] && !(entityType === 'authors' && sort === 'voice'))
      .map((sort) => ({ text: t(LABELS[sort]), value: PREFIX + sort }))
  }, [current, entityType, sorts, t])
}

/** Audiobookshelf cannot sort by ratings, the module can; null: not such a sorting, or the module is not answering. */
export async function fetchRated(entityType: EntityType, query: string) {
  if (!isRatingSort(new URLSearchParams(query).get('sort'))) return null
  try {
    return await getShelf(entityType, query)
  } catch (error) {
    console.error('Free Library: sorting by ratings', error)
    return null
  }
}
