import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import type { Voice } from './api'
import StarIcon from './StarIcon'

/** The general rating of a narrator, the average of all ratings of all his recordings: microphone, star, number. */
export default function NarratorRating({ rating }: { rating: Voice['rating'] }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const number = rating && new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(rating.average)
  const label = rating && number ? t('FreeLibraryNarratorRating', { rating: number, votes: rating.votes }) : t('FreeLibraryNarratorNoRating')
  return (
    <span role="img" aria-label={label} title={label} className="inline-flex shrink-0 items-center gap-1 align-middle text-sm">
      <span className="material-symbols fill text-foreground-muted text-base leading-none">mic</span>
      <span className="flex text-lg">
        <StarIcon fill={(rating?.average ?? 0) / 10} />
      </span>
      <span className="min-w-[1.6em] text-start tabular-nums">{number ?? '–'}</span>
    </span>
  )
}
