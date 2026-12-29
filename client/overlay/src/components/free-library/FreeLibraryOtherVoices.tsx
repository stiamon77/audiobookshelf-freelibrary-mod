'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import Link from 'next/link'
import { Fragment } from 'react'
import { useVoices, useVoiceText } from './voices'

/** Continues the "Narrators" row of a book with links to its other recordings. */
export default function FreeLibraryOtherVoices({ itemId, libraryId }: { itemId: string; libraryId: string }) {
  const t = useTypeSafeTranslations()
  const text = useVoiceText()
  const others = useVoices(itemId, true).filter((voice) => voice.item !== itemId)
  if (!others.length) return null
  return (
    <div className="flex">
      <div className="w-32 shrink-0" />
      <div className="min-w-0 flex-1 text-base">
        <span className="text-foreground-muted">{t('FreeLibraryOtherVoices')} </span>
        {others.map((voice, index) => {
          const { name, details } = text(voice)
          return (
            <Fragment key={voice.item}>
              <Link href={`/library/${libraryId}/item/${voice.item}`} className="text-foreground link-underline">
                {name}
              </Link>
              {details && <span className="text-foreground-muted text-sm"> ({details})</span>}
              {index < others.length - 1 && <span className="text-foreground">, </span>}
            </Fragment>
          )
        })}
      </div>
    </div>
  )
}
