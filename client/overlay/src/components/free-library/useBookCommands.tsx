import { FreeLibraryError } from '@/app/(main)/settings/free-library/freeLibraryApi'
import type { ConfirmState } from '@/components/widgets/ConfirmDialog'
import { useSocket } from '@/contexts/SocketContext'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { TranslationKey } from '@/types/translations'
import { useLocale } from 'next-intl'
import { useCallback, useMemo } from 'react'
import { pollNow } from './activity'
import { cancelDownload, download, type FilesResult, hideBooks, removeFiles, waitForStops } from './api'
import { refreshCards } from './cards'
import type { StopPick } from './FreeLibraryStopForm'

export function useSize() {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  return useCallback(
    (bytes: number) => {
      const number = (value: number, digits: number) => new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value)
      if (bytes >= 1e9) return t('FreeLibraryGigabytes', { n: number(bytes / 1e9, 1) })
      return bytes > 0 && bytes < 1e6
        ? t('FreeLibraryKilobytes', { n: number(bytes / 1e3, 0) })
        : t('FreeLibraryMegabytes', { n: number(bytes / 1e6, bytes < 1e7 ? 1 : 0) })
    },
    [locale, t]
  )
}

/** In parts: the server answers each one soon enough, and an error does not undo what is already done. */
async function inParts(items: string[], size: number, command: (part: string[]) => Promise<FilesResult>): Promise<FilesResult> {
  const sum = { done: 0, playing: 0 }
  for (let i = 0; i < items.length; i += size) {
    const { done, playing } = await command(items.slice(i, i + size))
    sum.done += done
    sum.playing += playing
  }
  return sum
}

/** What the menu of a card and the bar of selected books can do. Every command resolves to true when it worked. */
export function useBookCommands(libraryId?: string) {
  const t = useTypeSafeTranslations()
  const size = useSize()
  const { showToast } = useGlobalToast()
  const { socket } = useSocket()

  return useMemo(() => {
    const run = async (work: () => Promise<void>) => {
      try {
        await work()
        return true
      } catch (error) {
        const code = error instanceof FreeLibraryError && error.code === 'busy' ? 'busy' : 'internal'
        showToast(t(`FreeLibraryError_${code}` as TranslationKey), { type: 'error' })
        return false
      } finally {
        pollNow()
        refreshCards()
      }
    }

    return {
      load: (items: string[]) =>
        run(async () => {
          const { done } = await inParts(items, 200, download)
          showToast(t('FreeLibraryQueued', { count: done }), { type: 'success' })
        }),

      cancel: (items: string[]) =>
        run(async () => {
          const { done } = await inParts(items, 200, cancelDownload)
          if (done) showToast(t('FreeLibraryCanceled', { count: done }), { type: 'success' })
        }),

      remove: (items: string[]) =>
        run(async () => {
          const { done, playing } = await inParts(items, 10, removeFiles)
          if (done) showToast(t('FreeLibraryRemovedMany', { count: done }), { type: 'success' })
          if (playing) showToast(t('FreeLibraryLeftPlaying', { count: playing }), { type: 'warning' })
        }),

      hide: (items: string[], { mine, common }: StopPick) =>
        run(async () => {
          const own = mine.length ? await hideBooks(items, mine, [false]) : null
          const all = common.length ? await hideBooks(items, common, [true]) : null
          await waitForStops()
          if (own) {
            // for this person the books are gone: tell the shelves so, the way the server reports a deleted book
            for (const id of own.mine) socket?.listeners('item_removed').forEach((listener) => listener({ id, libraryId }))
            showToast(t('FreeLibraryHiddenMany', { count: own.mine.length }), { type: 'success' })
          }
          if (all) showToast(t('FreeLibraryHiddenForAll', { count: all.common }), { type: 'success' })
        }),

      /** The question before deleting; `title` when it is about one book. */
      question: (count: number, bytes: number, title?: string): Omit<ConfirmState, 'onConfirm'> => ({
        isOpen: true,
        message: (
          <>
            <p>{title ? t('FreeLibraryRemoveConfirm', { title, size: size(bytes) }) : t('FreeLibraryRemoveManyConfirm', { count, size: size(bytes) })}</p>
            <p className="text-foreground-muted mt-2 text-base">{t(title ? 'FreeLibraryRemoveKeeps' : 'FreeLibraryRemoveManyKeeps')}</p>
          </>
        ),
        yesButtonText: t('FreeLibraryRemove'),
        yesButtonClassName: 'bg-error text-error-foreground'
      })
    }
  }, [libraryId, showToast, size, socket, t])
}
