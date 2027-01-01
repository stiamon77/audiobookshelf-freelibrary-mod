import type { ConfirmState } from '@/components/widgets/ConfirmDialog'
import type { MediaCardMoreMenuItem } from '@/components/widgets/media-card/MediaCardMoreMenu'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import { usePathname, useRouter } from 'next/navigation'
import { useCallback, useMemo } from 'react'
import { useCanCancel, useDownloadState, useFreeLibrary } from './activity'
import { setWish } from './api'
import { refreshCards, useCard } from './cards'
import { unpackStops, useStopChoices } from './FreeLibraryStopForm'
import { useMainVoice } from './mainVoice'
import { useBookCommands } from './useBookCommands'

/** Stock items the module's own come after. */
const ABOVE = ['openCollections', 'openPlaylists', 'openShare']

interface UseFreeLibraryMenuProps {
  itemId: string
  libraryId: string
  title: string
  author: string | null
  items: MediaCardMoreMenuItem[]
  onAction: (action: string, data?: Record<string, string>) => void
  setConfirmState: (state: ConfirmState | null) => void
}

/** Adds "Add to stop list", "Download to server" and "Delete files from server" to the menu of a book. */
export function useFreeLibraryMenu({ itemId, libraryId, title, author, items, onAction, setConfirmState }: UseFreeLibraryMenuProps) {
  const t = useTypeSafeTranslations()
  const router = useRouter()
  const locale = useLocale()
  const { showToast } = useGlobalToast()
  const pathname = usePathname()
  const library = useFreeLibrary(libraryId)
  const card = useCard(library ? itemId : null)
  const loading = useDownloadState(itemId) !== null
  const canCancel = useCanCancel(itemId)
  const { load, cancel, remove, hide, question } = useBookCommands(libraryId)
  const stopChoices = useStopChoices()
  const { change: changeMain } = useMainVoice(libraryId)

  const moreMenuItems = useMemo(() => {
    if (!library || !card) return items
    const own: MediaCardMoreMenuItem[] = []
    if (library.one_card && card.voices > 1) {
      const [mine, common] = card.main
      const lists = [
        { text: t('FreeLibraryFromMe'), data: { kind: 'main', common: '', on: mine ? '1' : '' } },
        { text: t('FreeLibraryFromAll'), data: { kind: 'main', common: '1', on: common ? '1' : '' } }
      ]
      if (library.admin) own.push({ text: t('FreeLibraryMakeMain'), subitems: lists.map((list) => ({ ...list, func: 'freeLibraryMain' })) })
      else own.push({ text: t(mine ? 'FreeLibraryNotMain' : 'FreeLibraryMakeMain'), func: 'freeLibraryMainOwn' })
    }
    if (library.stops || library.stops_common) {
      const choices = stopChoices({
        own: library.stops,
        forAll: library.stops_common,
        count: 1,
        author,
        narrator: card.narrators.join(', ') || null,
        genres: card.genres
      })
      own.push({ text: t('FreeLibraryAddToStopList'), subitems: choices.map((choice) => ({ ...choice, func: 'freeLibraryHide' })) })
    }
    if (card.wish !== undefined && card.sound) own.push({ text: t(card.wish ? 'FreeLibraryWishRemove' : 'FreeLibraryWish'), func: 'freeLibraryWish' })
    if (card.audio === false && !loading && library.can_download) own.push({ text: t('FreeLibraryLoadToServer'), func: 'freeLibraryLoad' })
    if (loading && canCancel) own.push({ text: t('FreeLibraryCancel'), func: 'freeLibraryCancel' })
    if (card.audio && library.can_remove) own.push({ text: t('FreeLibraryRemoveFiles'), func: 'freeLibraryRemove' })
    // without the files "Download" would save a silent track
    const stock = card.audio !== false ? items : items.filter((item) => item.func !== 'download')
    // next to the other "Add to …"; without them above the tools and the deletion
    const at =
      stock.findLastIndex((item) => ABOVE.includes(item.func ?? '')) + 1 || stock.findIndex((item) => item.subitems || item.func === 'deleteLibraryItem')
    const place = at < 0 ? stock.length : at
    return [...stock.slice(0, place), ...own.map((item) => ({ ...item, own: true })), ...stock.slice(place)]
  }, [author, canCancel, card, items, library, loading, stopChoices, t])

  const handleMoreAction = useCallback(
    (action: string, data?: Record<string, string>) => {
      if (action === 'freeLibraryLoad') {
        void load([itemId])
      } else if (action === 'freeLibraryWish') {
        setWish([itemId], !card?.wish, locale)
          .then(() => showToast(t(card?.wish ? 'FreeLibraryWishGone' : 'FreeLibraryWishDone'), { type: 'success' }))
          .catch(() => showToast(t('FreeLibraryError_internal'), { type: 'error' }))
          .finally(refreshCards)
      } else if (action === 'freeLibraryCancel') {
        void cancel([itemId])
      } else if (action === 'freeLibraryMainOwn') {
        void changeMain(itemId, { mine: !card?.main[0] })
      } else if (action === 'freeLibraryMain') {
        const on = (value?: string) => (value ? value === '1' : undefined)
        void changeMain(itemId, { mine: on(data?.mine), common: on(data?.common) })
      } else if (action === 'freeLibraryHide') {
        const pick = unpackStops(data)
        void hide([itemId], pick).then((done) => {
          if (done && pick.mine.length && pathname.includes(`/item/${itemId}`)) router.push(`/library/${libraryId}`)
        })
      } else if (action === 'freeLibraryRemove') {
        setConfirmState({
          ...question(1, card?.size ?? 0, title),
          onConfirm: () => {
            setConfirmState(null)
            void remove([itemId])
          }
        })
      } else {
        onAction(action, data)
      }
    },
    [cancel, card, changeMain, hide, itemId, libraryId, load, locale, onAction, pathname, question, remove, router, setConfirmState, showToast, t, title]
  )
  return { moreMenuItems, handleMoreAction }
}
