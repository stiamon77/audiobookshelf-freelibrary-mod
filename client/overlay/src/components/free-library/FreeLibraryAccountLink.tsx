'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import Link from 'next/link'
import { useEffect, useState } from 'react'
import { getStops } from './api'

/** The way to the stop list from the account page; hidden when stop lists are switched off. */
export default function FreeLibraryAccountLink() {
  const t = useTypeSafeTranslations()
  const [enabled, setEnabled] = useState(false)
  useEffect(() => {
    getStops()
      .then((lists) => setEnabled(lists.enabled))
      .catch(() => {})
  }, [])
  if (!enabled) return null
  return (
    <Link href="/account/free-library" className="border-border hover:bg-primary-hover flex w-full items-center gap-3 rounded-md border p-3">
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">{t('HeaderFreeLibraryStops')}</span>
        <span className="text-foreground-muted block text-sm">{t('FreeLibraryStopsLinkHelp')}</span>
      </span>
      <span className="material-symbols text-xl rtl:rotate-180" aria-hidden="true">
        chevron_right
      </span>
    </Link>
  )
}
