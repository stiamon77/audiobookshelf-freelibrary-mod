import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import type { Voice } from './api'
import { useMainVoice } from './mainVoice'

interface PinButtonProps {
  item: string
  libraryId: string
  main: Voice['main']
}

/** A pin at a recording. Yellow: chosen by this person; white: chosen by the administrator for everybody; an outline: neither. */
export default function PinButton({ item, libraryId, main: [mine, common] }: PinButtonProps) {
  const t = useTypeSafeTranslations()
  const { change, busy } = useMainVoice(libraryId)
  const text = t(mine ? 'FreeLibraryNotMain' : 'FreeLibraryMakeMain')
  return (
    <Tooltip text={!mine && common ? `${text} (${t('FreeLibraryMainByAdmin')})` : text} position="top" className="flex shrink-0">
      <button
        type="button"
        aria-label={text}
        aria-pressed={mine}
        disabled={busy}
        onClick={(event) => {
          event.stopPropagation()
          void change(item, { mine: !mine })
        }}
        className="hover:bg-primary-hover flex h-11 w-11 cursor-pointer items-center justify-center rounded-md disabled:cursor-wait md:h-8 md:w-8"
      >
        <span
          aria-hidden="true"
          className={mergeClasses(
            'material-symbols text-xl',
            (mine || common) && 'fill',
            mine ? 'text-yellow-400' : common ? 'text-foreground' : 'text-foreground-subdued'
          )}
        >
          push_pin
        </span>
      </button>
    </Tooltip>
  )
}
