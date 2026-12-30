import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useFreeLibrary } from './activity'
import PinButton from './PinButton'
import { useVoices } from './voices'

/** On the page of a book, after its narrators: is this recording the main one, and the pin to make it so. */
export default function FreeLibraryMainMark({ itemId, libraryId }: { itemId: string; libraryId: string }) {
  const t = useTypeSafeTranslations()
  const library = useFreeLibrary(libraryId)
  const voices = useVoices(itemId, !!library?.one_card)
  const own = voices.find((voice) => voice.item === itemId)
  if (!library?.one_card || !own || voices.length < 2) return null
  const [mine, common] = own.main
  return (
    <span className="-my-2 ms-1 inline-flex items-center align-middle">
      <PinButton item={itemId} libraryId={libraryId} main={own.main} />
      {(mine || common) && (
        <span className={mine ? 'text-sm text-yellow-400' : 'text-foreground-muted text-sm'}>{t(mine ? 'FreeLibraryIsMain' : 'FreeLibraryMainByAdmin')}</span>
      )}
    </span>
  )
}
