import type { ConfirmState } from '@/components/widgets/ConfirmDialog'
import type { MediaCardMoreMenuItem } from '@/components/widgets/media-card/MediaCardMoreMenu'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { usePathname, useRouter } from 'next/navigation'
import { useCallback, useMemo } from 'react'
import { useCanCancel, useDownloadState, useFreeLibrary } from './activity'
import type { HideKind } from './api'
import { useCard } from './cards'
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
  const pathname = usePathname()
  const library = useFreeLibrary(libraryId)
  const card = useCard(library ? itemId : null)
  const loading = useDownloadState(itemId) !== null
  const canCancel = useCanCancel(itemId)
  const { load, cancel, remove, hide, question } = useBookCommands(libraryId)

  const moreMenuItems = useMemo(() => {
    if (!library || !card) return items
    const own: MediaCardMoreMenuItem[] = []
    if (library.stops || library.stops_common) {
      const subitems = [{ text: t('FreeLibraryBook', { count: 1 }), func: 'freeLibraryHide', data: { kind: 'book', common: '' } }]
      if (author) {
        const name = author.length > 40 ? `${author.slice(0, 39)}…` : author
        subitems.unshift({
          text: t(author.includes(',') ? 'FreeLibraryAuthorsNamed' : 'FreeLibraryAuthorNamed', { name }),
          func: 'freeLibraryHide',
          data: { kind: 'author', common: '' }
        })
      }
      // an administrator is a listener too: first his own list, then the one for everybody
      const forAll = library.stops_common
        ? subitems.map((item) => ({ ...item, text: t('FreeLibraryForAll', { what: item.text }), data: { ...item.data, common: '1' } }))
        : []
      own.push({ text: t('FreeLibraryAddToStopList'), subitems: [...(library.stops ? subitems : []), ...forAll] })
    }
    if (!card.audio && !loading && library.can_download) own.push({ text: t('FreeLibraryLoadToServer'), func: 'freeLibraryLoad' })
    if (loading && canCancel) own.push({ text: t('FreeLibraryCancel'), func: 'freeLibraryCancel' })
    if (card.audio && library.can_remove) own.push({ text: t('FreeLibraryRemoveFiles'), func: 'freeLibraryRemove' })
    // without the files "Download" would save a silent track
    const stock = card.audio ? items : items.filter((item) => item.func !== 'download')
    // next to the other "Add to …"; without them above the tools and the deletion
    const at =
      stock.findLastIndex((item) => ABOVE.includes(item.func ?? '')) + 1 || stock.findIndex((item) => item.subitems || item.func === 'deleteLibraryItem')
    const place = at < 0 ? stock.length : at
    return [...stock.slice(0, place), ...own.map((item) => ({ ...item, own: true })), ...stock.slice(place)]
  }, [author, canCancel, card, items, library, loading, t])

  const handleMoreAction = useCallback(
    (action: string, data?: Record<string, string>) => {
      if (action === 'freeLibraryLoad') {
        void load([itemId])
      } else if (action === 'freeLibraryCancel') {
        void cancel([itemId])
      } else if (action === 'freeLibraryHide') {
        void hide([itemId], [data?.kind as HideKind], [!!data?.common]).then((done) => {
          if (done && !data?.common && pathname.includes(`/item/${itemId}`)) router.push(`/library/${libraryId}`)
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
    [cancel, card, hide, itemId, libraryId, load, onAction, pathname, question, remove, router, setConfirmState, title]
  )
  return { moreMenuItems, handleMoreAction }
}
