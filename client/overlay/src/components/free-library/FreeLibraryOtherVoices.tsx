'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import Link from 'next/link'
import NarratorRating from './NarratorRating'
import { usePlayVoice, useVoices, useVoiceText, type VoiceBook } from './voices'

/** Continues the "Narrators" row of a book with its other recordings: play at once, or open the page. */
export default function FreeLibraryOtherVoices({ itemId, ...book }: VoiceBook & { itemId: string }) {
  const t = useTypeSafeTranslations()
  const text = useVoiceText()
  const others = useVoices(itemId, true).filter((voice) => voice.item !== itemId)
  const { play, starting, isPlaying } = usePlayVoice(book)
  if (!others.length) return null
  return (
    <div className="flex">
      <div className="w-32 shrink-0" />
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 text-base">
        <span className="text-foreground-muted">{t('FreeLibraryOtherVoices')}</span>
        {others.map((voice) => {
          const { name, details } = text(voice)
          const label = t(isPlaying(voice) ? 'FreeLibraryPauseVoice' : 'FreeLibraryListenTo', { name })
          return (
            <span key={voice.item} className="inline-flex min-w-0 items-center">
              <Tooltip text={label} position="top" className="flex shrink-0">
                <button
                  type="button"
                  aria-label={label}
                  disabled={starting !== null}
                  onClick={() => play(voice)}
                  className="text-success hover:bg-primary-hover -ms-2.5 flex h-11 w-11 cursor-pointer items-center justify-center rounded-md disabled:cursor-wait md:-ms-1 md:h-7 md:w-7"
                >
                  <span className="material-symbols fill text-2xl" aria-hidden="true">
                    {isPlaying(voice) ? 'pause' : 'play_arrow'}
                  </span>
                </button>
              </Tooltip>
              <span className="min-w-0">
                <Link href={`/library/${book.libraryId}/item/${voice.item}`} className="text-foreground link-underline">
                  {name}
                </Link>
                {details && <span className="text-foreground-muted text-sm whitespace-nowrap"> ({details})</span>}
                {voice.rated && (
                  <span className="ms-2">
                    <NarratorRating rating={voice.rating} />
                  </span>
                )}
              </span>
            </span>
          )
        })}
      </div>
    </div>
  )
}
