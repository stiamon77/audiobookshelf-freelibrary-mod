'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useLocale } from 'next-intl'
import type { Mark } from './api'

const VALUES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] as const

interface RatingRowProps {
  label: string
  mark: Mark
  disabled: boolean
  onRate: (value: number) => void
}

/** Ten numbers; a second press on the same one takes the rating back. */
export default function RatingRow({ label, mark, disabled, onRate }: RatingRowProps) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const average = mark.average === null ? null : new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(mark.average)
  return (
    <div>
      <p className="mb-1 text-sm">
        <span className="font-semibold">{label}</span>
        <span className="text-foreground-muted"> · {average ? t('FreeLibraryAverage', { rating: average, votes: mark.votes }) : t('FreeLibraryNoVotes')}</span>
      </p>
      <div role="group" aria-label={label} className="flex max-w-96 gap-1">
        {VALUES.map((value) => (
          <button
            key={value}
            type="button"
            disabled={disabled}
            aria-pressed={mark.mine === value}
            aria-label={mark.mine === value ? t('FreeLibraryUnrate', { n: value }) : t('FreeLibraryRate', { n: value })}
            onClick={() => onRate(mark.mine === value ? 0 : value)}
            className={mergeClasses(
              'border-border h-9 min-w-0 flex-1 cursor-pointer rounded-md border text-sm tabular-nums disabled:cursor-not-allowed',
              value <= mark.mine ? 'bg-success text-white' : 'bg-primary hover:bg-primary-hover'
            )}
          >
            {value}
          </button>
        ))}
      </div>
    </div>
  )
}
