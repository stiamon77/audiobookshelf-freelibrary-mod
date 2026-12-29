'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useDownloadState } from './activity'

/** "Downloading 45%" at the bottom of a cover. */
export default function FreeLibraryBadge({ itemId }: { itemId?: string }) {
  const t = useTypeSafeTranslations()
  const state = useDownloadState(itemId)
  if (state === null) return null
  return (
    <div className="absolute inset-x-0 bottom-0 z-10 bg-black/80 text-center text-white" style={{ padding: '0.25em 0.25em 0.4em' }}>
      <p className="truncate" style={{ fontSize: '0.75em' }}>
        {state === 'queued' ? t('FreeLibraryCardQueued') : t('FreeLibraryCardLoading', { n: state })}
      </p>
    </div>
  )
}
