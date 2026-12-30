import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { Series } from '@/types/api'

/** On the card of a series: how many others are inside. */
export default function FreeLibrarySubseries({ series }: { series: Series }) {
  const t = useTypeSafeTranslations()
  const count = (series as Series & { subseries?: number }).subseries
  if (!count) return null
  const text = t('FreeLibrarySubseries', { count })
  return (
    <Tooltip text={text} position="right" lazy className="absolute inset-s-[0.375em] bottom-[0.375em] z-30">
      <span
        cy-id="freeLibrarySubseries"
        role="img"
        aria-label={text}
        className="flex h-[1.5em] items-center justify-center gap-[0.2em] rounded-full bg-black/70 px-[0.45em] text-gray-200 shadow-sm"
      >
        <span aria-hidden="true" className="material-symbols" style={{ fontSize: '0.95em' }}>
          account_tree
        </span>
        <span aria-hidden="true" className="leading-none" style={{ fontSize: '0.85em' }}>
          {count}
        </span>
      </span>
    </Tooltip>
  )
}
