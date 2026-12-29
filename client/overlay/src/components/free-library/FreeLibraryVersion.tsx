'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import Link from 'next/link'
import { useEffect, useState } from 'react'
import { getModVersion, type ModVersion } from './api'

const CHECK_MS = 30 * 60_000

interface FreeLibraryVersionProps {
  /** The version of Audiobookshelf that is offered as an update, if any. */
  newServer?: string
  variant: 'compact' | 'row'
}

/** Under the version of Audiobookshelf: the version of the module, and is it ready for the offered update. */
export default function FreeLibraryVersion({ newServer, variant }: FreeLibraryVersionProps) {
  const t = useTypeSafeTranslations()
  const [mod, setMod] = useState<ModVersion | null>(null)

  useEffect(() => {
    const load = () =>
      getModVersion()
        .then(setMod)
        .catch(() => {})
    void load()
    const timer = setInterval(() => !document.hidden && load(), CHECK_MS)
    return () => clearInterval(timer)
  }, [])

  if (!mod) return null
  const row = variant === 'row'
  // not mergeClasses: it takes text-xxs for a color and drops it
  const line = `flex items-center gap-1 mt-1 ${row ? 'text-xs' : 'text-xxs justify-center text-center leading-3'}`
  const version = mod.latest
    ? t(row ? 'FreeLibraryModNew' : 'FreeLibraryModNewShort', { version: mod.latest })
    : t(row ? 'FreeLibraryModVersion' : 'FreeLibraryModShort', { version: mod.version })
  const tone = mod.latest ? 'text-warning' : 'text-foreground-muted'
  const ready = newServer && mod.servers ? mod.servers.includes(newServer) : null

  return (
    <div cy-id="freeLibraryVersion">
      {mod.admin ? (
        <Link href="/settings/free-library" className={`${line} ${tone} hover:text-foreground underline`}>
          {version}
        </Link>
      ) : (
        <p className={`${line} ${tone}`}>{version}</p>
      )}
      {newServer && ready !== null && (
        <Tooltip text={t(ready ? 'FreeLibraryModReadyHelp' : 'FreeLibraryModMissingHelp', { version: newServer })} position="right">
          <p tabIndex={0} className={`${line} rounded-sm font-semibold ${ready ? 'text-success' : 'text-error'}`}>
            <span className="material-symbols text-sm leading-none" aria-hidden="true">
              {ready ? 'check_circle' : 'error'}
            </span>
            {t(ready ? (row ? 'FreeLibraryModReady' : 'FreeLibraryModReadyShort') : row ? 'FreeLibraryModMissing' : 'FreeLibraryModMissingShort', {
              version: newServer
            })}
          </p>
        </Tooltip>
      )}
    </div>
  )
}
