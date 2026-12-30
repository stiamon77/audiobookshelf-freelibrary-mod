import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { ReactNode } from 'react'

interface FreeLibraryMenuItemProps {
  /** The first and the last of the module's items that stand together. */
  first: boolean
  last: boolean
  /** Nothing stands above or below them, so no line is needed there. */
  top: boolean
  bottom: boolean
  children: ReactNode
}

/** Shows which items of a menu belong to the module: a heading, a stripe on the left, lines around. */
export default function FreeLibraryMenuItem({ first, last, top, bottom, children }: FreeLibraryMenuItemProps) {
  const t = useTypeSafeTranslations()
  const stripe = <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 start-0 z-10 w-[3px] bg-yellow-400" />
  return (
    <>
      {first && !top && <div role="separator" className="border-border my-1 border-t" />}
      {first && (
        <div role="presentation" className="bg-foreground/5 text-foreground relative flex items-center gap-1.5 px-2 pt-1.5 pb-1 text-xs font-semibold">
          {stripe}
          <span className="material-symbols text-foreground-muted text-base leading-none" aria-hidden="true">
            local_library
          </span>
          {t('HeaderFreeLibrary')}
        </div>
      )}
      <div role="presentation" className="bg-foreground/5 relative">
        {stripe}
        {children}
      </div>
      {last && !bottom && <div role="separator" className="border-border my-1 border-t" />}
    </>
  )
}
