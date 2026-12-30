import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import type { Voice } from './api'
import StarIcon from './StarIcon'

/** The general rating of a narrator: the average of all ratings of all his recordings. `short`: one star and the number, inside a line. */
export default function NarratorRating({ rating, short = false }: { rating: Voice['rating']; short?: boolean }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const average = rating?.average ?? 0
  const number = new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(average)
  const label = rating ? t('FreeLibraryNarratorRating', { rating: number, votes: rating.votes }) : t('FreeLibraryNarratorNoRating')
  if (short) {
    return (
      <span role="img" aria-label={label} title={label} className="ms-1 inline-flex items-center gap-0.5 align-middle text-sm">
        <span className="flex text-base">
          <StarIcon fill={average / 10} />
        </span>
        <span className="tabular-nums">{number}</span>
      </span>
    )
  }
  return (
    <span role="img" aria-label={label} className="flex shrink-0 flex-col items-end">
      <span className="flex text-base">
        {[0, 2, 4, 6, 8].map((below) => (
          <StarIcon key={below} fill={Math.min(1, Math.max(0, (average - below) / 2))} />
        ))}
      </span>
      <span className="text-xs tabular-nums opacity-90">
        {rating ? t('FreeLibraryNarratorShort', { rating: number, votes: rating.votes }) : t('FreeLibraryNoVotesShort')}
      </span>
    </span>
  )
}
