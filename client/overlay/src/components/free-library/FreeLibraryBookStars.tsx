'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useLocale } from 'next-intl'
import { useState } from 'react'
import { rate } from './api'
import { useItemInfo } from './itemInfo'
import StarIcon from './StarIcon'
import Stars from './Stars'

const SIZE = 'text-4xl md:text-2xl'

function RowIcon({ icon, text }: { icon: string; text: string }) {
  return (
    <Tooltip text={text} position="bottom">
      <span role="img" aria-label={text} className="material-symbols fill text-foreground-muted block text-2xl md:text-xl">
        {icon}
      </span>
    </Tooltip>
  )
}

/** Under the cover: what the community thinks of the book, and what I do. */
export default function FreeLibraryBookStars({ itemId }: { itemId: string }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const { showToast } = useGlobalToast()
  const { info, run } = useItemInfo(itemId)
  const [preview, setPreview] = useState<number | null>(null)
  if (!info?.community && !info?.book) return null
  const { community, book } = info
  const number = (value: number) => new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)
  const mine = preview ?? book?.mine ?? 0

  return (
    <div className="grid grid-cols-[auto_auto_2.25rem] items-center justify-center gap-x-2 gap-y-2">
      {community && (
        <>
          <RowIcon icon="groups" text={t('FreeLibraryCommunityVotes', { rating: number(community.rating), votes: community.votes })} />
          <span className={mergeClasses('flex', SIZE)}>
            {[0, 2, 4, 6, 8].map((below) => (
              <StarIcon key={below} fill={Math.min(1, Math.max(0, (community.rating - below) / 2))} />
            ))}
          </span>
          <span aria-hidden="true" className="font-semibold tabular-nums">
            {number(community.rating)}
          </span>
        </>
      )}
      {book && (
        <>
          <RowIcon
            icon="person"
            text={mine ? t('FreeLibraryOfTen', { label: t('FreeLibraryMyBook'), n: mine }) : t('FreeLibraryNotRated', { label: t('FreeLibraryMyBook') })}
          />
          <Stars
            label={t('FreeLibraryMyBook')}
            value={book.mine}
            onRate={(value) => run((lang) => rate(itemId, 'book', value, lang)).catch(() => showToast(t('FreeLibraryError_internal'), { type: 'error' }))}
            onPreview={setPreview}
            className={mergeClasses(SIZE, '-my-1 py-1')}
          />
          <span aria-hidden="true" className={mergeClasses('tabular-nums', mine ? 'font-semibold' : 'text-foreground-muted')}>
            {mine ? number(mine) : '–'}
          </span>
        </>
      )}
    </div>
  )
}
