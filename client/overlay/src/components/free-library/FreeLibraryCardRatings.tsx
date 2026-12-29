'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useLibrary } from '@/contexts/LibraryContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import { useFreeLibrary } from './activity'
import { useCard } from './cards'
import StarIcon from './StarIcon'

interface FreeLibraryCardRatingsProps {
  itemId: string
  /** Only keeps the place: the bookshelf measures its rows on an empty card. */
  isSkeleton?: boolean
}

/** Under a small cover: a star for the community on the left, one for this server on the right. */
export default function FreeLibraryCardRatings({ itemId, isSkeleton = false }: FreeLibraryCardRatingsProps) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const { library } = useLibrary()
  const ours = useFreeLibrary(library.id)?.ratings ?? false
  const rating = useCard(ours && !isSkeleton ? itemId : null)?.rating
  if (!ours) return null

  const star = (value: number | null | undefined, label: string) => {
    if (!value) return <span />
    const number = new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)
    const text = t('FreeLibraryOfTen', { label, n: number })
    return (
      <Tooltip text={text} position="bottom" lazy>
        <span role="img" aria-label={text} className="flex items-center gap-[0.2em]">
          <span className="flex" style={{ fontSize: '1.35em' }}>
            <StarIcon fill={value / 10} />
          </span>
          <span className="tabular-nums">{number}</span>
        </span>
      </Tooltip>
    )
  }
  return (
    <div cy-id="freeLibraryRatings" className="flex items-center justify-between" style={{ fontSize: '0.8em', height: '1.6em' }}>
      {star(rating?.[0], t('FreeLibraryCommunityShort'))}
      {star(rating?.[1], t('FreeLibraryServerShort'))}
    </div>
  )
}
