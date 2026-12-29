'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import { useItemInfo } from './itemInfo'

/** Community and server ratings, next to the buttons. */
export default function FreeLibraryRatings({ itemId }: { itemId: string }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const { info } = useItemInfo(itemId)
  const format = (value: number) => new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)
  const parts = [
    info?.community && t('FreeLibraryCommunityMark', { rating: format(info.community.rating), votes: info.community.votes }),
    info?.book?.average && t('FreeLibraryServerMark', { rating: format(info.book.average), votes: info.book.votes })
  ].filter(Boolean)
  if (!parts.length) return null
  return <p className="ms-2 min-w-0 flex-1 basis-56 py-1 text-sm">{parts.join(' ')}</p>
}
