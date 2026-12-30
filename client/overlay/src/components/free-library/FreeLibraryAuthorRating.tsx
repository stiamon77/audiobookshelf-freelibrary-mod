'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import { useEffect, useState } from 'react'
import { useFreeLibrary } from './activity'
import { getAuthors } from './api'
import RatingIcon from './RatingIcon'

type Ratings = Awaited<ReturnType<typeof getAuthors>>

/** All authors at once, for all the cards on the page. */
let kept: { at: number; answer: Promise<Ratings> } | null = null
export const forgetAuthors = () => void (kept = null)

function ask() {
  if (!kept || Date.now() - kept.at > 60_000) kept = { at: Date.now(), answer: getAuthors() }
  return kept.answer
}

/** On the card of an author: the average of the books, on the left by the community, on the right by this server. */
export default function FreeLibraryAuthorRating({ name, libraryId }: { name: string; libraryId: string }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const ours = useFreeLibrary(libraryId)?.ratings ?? false
  const [rating, setRating] = useState<Ratings[string] | null>(null)
  useEffect(() => {
    if (!ours) return
    let active = true
    ask()
      .then((all) => active && setRating(all[name] ?? null))
      .catch(forgetAuthors)
    return () => {
      active = false
    }
  }, [name, ours])
  if (!ours || !rating) return null

  const star = (value: number | null, who: string, icon: 'groups' | 'person') => {
    if (!value) return null
    const number = new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)
    const text = t('FreeLibraryOfTenAuthor', { label: who, n: number })
    return (
      <span role="img" aria-label={text} title={text} className="flex items-center gap-[0.1em]">
        <RatingIcon icon={icon} fill={value / 10} />
        <span className="tabular-nums">{number}</span>
      </span>
    )
  }
  return (
    <div cy-id="freeLibraryAuthorRating" className="flex items-center justify-between text-[0.7em] text-white">
      <span className="flex items-center">{star(rating[0], t('FreeLibraryCommunityShort'), 'groups')}</span>
      <span className="flex items-center">{star(rating[1], t('FreeLibraryServerShort'), 'person')}</span>
    </div>
  )
}
