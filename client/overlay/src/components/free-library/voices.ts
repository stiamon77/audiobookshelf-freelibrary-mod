import { getPlayableLibraryItemAction } from '@/app/actions/mediaActions'
import { useMediaContext } from '@/contexts/MediaContext'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { formatDuration } from '@/lib/formatDuration'
import { useCallback, useEffect, useState } from 'react'
import { getVoices, type Voice } from './api'

const NAMES = 2
const FRESH_MS = 30_000
const cache = new Map<string, { at: number; voices: Voice[] }>()
const open = new Set<() => void>()

/** Somebody rated a recording: the lists on the screen ask again. */
export function refreshVoices() {
  cache.clear()
  open.forEach((reload) => reload())
}

/** Recordings of the same book, the given one first; asked for only when `wanted`. */
export function useVoices(itemId: string, wanted: boolean): Voice[] {
  const [found, setFound] = useState<{ itemId: string; voices: Voice[] } | null>(null)
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    const reload = () => setTurn((n) => n + 1)
    open.add(reload)
    return () => {
      open.delete(reload)
    }
  }, [])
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
  }, [itemId, wanted, turn])
  return found?.itemId === itemId ? found.voices : []
}

export function useVoiceText() {
  const t = useTypeSafeTranslations()
  return useCallback(
    (voice: Voice) => ({
      name: voice.text
        ? t('FreeLibraryOnlyText')
        : voice.narrators.length > NAMES
          ? t('FreeLibraryAndMore', { names: voice.narrators.slice(0, NAMES).join(', '), n: voice.narrators.length - NAMES })
          : voice.narrators.join(', ') || t('FreeLibraryUnknownNarrator'),
      details: [voice.lang, voice.seconds ? formatDuration(voice.seconds, t) : null].filter(Boolean).join(', ')
    }),
    [t]
  )
}

export interface VoiceBook {
  libraryId: string
  title: string
  author: string
}

/** Starts a recording, or pauses it if it is the one being played. */
export function usePlayVoice({ libraryId, title, author }: VoiceBook) {
  const t = useTypeSafeTranslations()
  const { showToast } = useGlobalToast()
  const { playItem, beginPlayRequest, isPlaying, isStreaming, playerControls } = useMediaContext()
  const [starting, setStarting] = useState<string | null>(null)

  const play = async (voice: Voice) => {
    if (isStreaming(voice.item, null)) return playerControls.playPause()
    const isCurrentRequest = beginPlayRequest()
    setStarting(voice.item)
    try {
      const libraryItem = await getPlayableLibraryItemAction(voice.item)
      if (!isCurrentRequest()) return
      const queued = {
        libraryItemId: voice.item,
        libraryId,
        episodeId: null,
        title,
        subtitle: author,
        caption: '',
        duration: voice.seconds,
        coverPath: libraryItem.media.coverPath ?? null
      }
      await playItem({ libraryItem, episodeId: null, queueItems: [queued] })
    } catch {
      showToast(t('FreeLibraryError_internal'), { type: 'error' })
    } finally {
      setStarting(null)
    }
  }
  return { play, starting, isPlaying: (voice: Voice) => isPlaying(voice.item, null) }
}
