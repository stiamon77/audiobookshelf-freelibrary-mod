import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { formatDuration } from '@/lib/formatDuration'
import { useCallback, useEffect, useState } from 'react'
import { getVoices, type Voice } from './api'

const NAMES = 2
const FRESH_MS = 30_000
const cache = new Map<string, { at: number; voices: Voice[] }>()

/** Recordings of the same book, the given one first; asked for only when `wanted`. */
export function useVoices(itemId: string, wanted: boolean): Voice[] {
  const [found, setFound] = useState<{ itemId: string; voices: Voice[] } | null>(null)
  useEffect(() => {
    if (!wanted) return
    const kept = cache.get(itemId)
    if (kept && Date.now() - kept.at < FRESH_MS) {
      setFound({ itemId, voices: kept.voices })
      return
    }
    let active = true
    getVoices(itemId)
      .then((voices) => {
        if (cache.size > 500) cache.clear()
        cache.set(itemId, { at: Date.now(), voices })
        if (active) setFound({ itemId, voices })
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [itemId, wanted])
  return found?.itemId === itemId ? found.voices : []
}

export function useVoiceText() {
  const t = useTypeSafeTranslations()
  return useCallback(
    (voice: Voice) => ({
      name:
        voice.narrators.length > NAMES
          ? t('FreeLibraryAndMore', { names: voice.narrators.slice(0, NAMES).join(', '), n: voice.narrators.length - NAMES })
          : voice.narrators.join(', ') || t('FreeLibraryUnknownNarrator'),
      details: [voice.lang, voice.seconds ? formatDuration(voice.seconds, t) : null].filter(Boolean).join(', ')
    }),
    [t]
  )
}
