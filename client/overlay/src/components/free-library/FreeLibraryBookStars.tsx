'use client'

import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { rate } from './api'
import { useItemInfo } from './itemInfo'
import Stars from './Stars'

/** My rating of the book, under its cover. */
export default function FreeLibraryBookStars({ itemId }: { itemId: string }) {
  const t = useTypeSafeTranslations()
  const { showToast } = useGlobalToast()
  const { info, run } = useItemInfo(itemId)
  if (!info?.book) return null
  return (
    <Stars
      label={t('FreeLibraryMyBook')}
      value={info.book.mine}
      onRate={(value) => run((lang) => rate(itemId, 'book', value, lang)).catch(() => showToast(t('FreeLibraryError_internal'), { type: 'error' }))}
      className="-ms-1 self-start text-4xl md:text-3xl"
    />
  )
}
