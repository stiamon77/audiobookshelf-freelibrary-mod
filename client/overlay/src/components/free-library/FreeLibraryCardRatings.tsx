'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useLibrary } from '@/contexts/LibraryContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import { useMemo } from 'react'
import { useFreeLibrary } from './activity'
import type { CardInfo } from './api'
import { useCard, useCards } from './cards'
import RatingIcon from './RatingIcon'

const NOTHING: string[] = []
type Rating = CardInfo['rating']

interface FreeLibraryCardRatingsProps {
  itemId: string
  /** Books of a series: the card shows their average instead. */
  series?: readonly string[]
  /** Only keeps the place: the bookshelf measures its rows on an empty card. */
  isSkeleton?: boolean
}

/** The average over the books of a series that have a rating. A book with several recordings counts once. */
function averages(cards: { card: CardInfo }[]): Rating {
  const of = (index: 0 | 1 | 2, key: (card: CardInfo, i: number) => number) => {
    const values = new Map<number, number>()
    cards.forEach(({ card }, i) => {
      const value = card.rating[index]
      if (value) values.set(key(card, i), value)
    })
    return values.size ? [...values.values()].reduce((sum, value) => sum + value, 0) / values.size : null
  }
  const book = (card: CardInfo) => card.book
  return [of(0, book), of(1, book), of(2, (_, i) => i)]
}

/** Under a small cover: the community on the left; on the right the book and the narrator as rated on this server. */
export default function FreeLibraryCardRatings({ itemId, series, isSkeleton = false }: FreeLibraryCardRatingsProps) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const { library } = useLibrary()
  const ours = useFreeLibrary(library.id)?.ratings ?? false
  const list = series?.join() ?? ''
  const books = useMemo(() => (ours && !isSkeleton && list ? list.split(',') : NOTHING), [isSkeleton, list, ours])
  const one = useCard(ours && !isSkeleton && !series ? itemId : null)
  const many = useCards(books)
  const rating = series ? averages(many) : one?.rating
  if (!ours) return null

  const star = (value: number | null | undefined, label: string, icon: 'groups' | 'person' | 'mic') => {
    if (!value) return null
    const number = new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)
    const text = t(series ? 'FreeLibraryOfTenSeries' : 'FreeLibraryOfTen', { label, n: number })
    return (
      <Tooltip text={text} position="bottom" lazy>
        <span role="img" aria-label={text} className="flex items-center gap-[0.2em]">
          <RatingIcon icon={icon} fill={value / 10} />
          <span className="tabular-nums">{number}</span>
        </span>
      </Tooltip>
    )
  }
  return (
    <div cy-id="freeLibraryRatings" className="@container flex items-center justify-between" style={{ fontSize: '0.8em', height: '1.6em' }}>
      <span className="flex items-center">{star(rating?.[0], t('FreeLibraryCommunityShort'), 'groups')}</span>
      <span className="flex items-center gap-[0.5em]">
        {star(rating?.[1], t('FreeLibraryServerBook'), 'person')}
        {star(rating?.[2], t('FreeLibraryServerVoice'), 'mic')}
      </span>
    </div>
  )
}
