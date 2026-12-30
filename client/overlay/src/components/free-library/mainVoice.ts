import { revalidateLibraryLayoutAction } from '@/app/actions/libraryActions'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useRouter } from 'next/navigation'
import { useCallback, useState } from 'react'
import { type MainChange, setMain } from './api'
import { refreshCards } from './cards'
import { refreshVoices } from './voices'

const shelves = new Set<() => void>()

/** Another recording may stand for a book now: whoever shows a shelf asks for it again. */
export function onShelvesChanged(listener: () => void) {
  shelves.add(listener)
  return () => {
    shelves.delete(listener)
  }
}

/** Which recording of a book stands on the shelves: for this person, and for all listeners if he is an administrator. */
export function useMainVoice(libraryId: string) {
  const t = useTypeSafeTranslations()
  const router = useRouter()
  const { showToast } = useGlobalToast()
  const [busy, setBusy] = useState(false)

  const change = useCallback(
    async (item: string, lists: MainChange) => {
      setBusy(true)
      try {
        await setMain(item, lists)
        showToast(t(lists.mine || lists.common ? 'FreeLibraryMainSet' : 'FreeLibraryMainUnset'), { type: 'success' })
        await revalidateLibraryLayoutAction(libraryId)
        router.refresh()
      } catch {
        showToast(t('FreeLibraryError_internal'), { type: 'error' })
      } finally {
        setBusy(false)
        refreshVoices()
        refreshCards()
        shelves.forEach((listener) => listener())
      }
    },
    [libraryId, router, showToast, t]
  )
  return { change, busy }
}
