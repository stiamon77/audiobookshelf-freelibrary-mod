'use client'

import Modal from '@/components/modals/Modal'
import Btn from '@/components/ui/Btn'
import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import { usePathname, useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { getModVersion, type ModVersion } from './api'
import { SHOW_UPDATE, UPDATE_HASH } from './events'

const CHECK_MS = 30 * 60_000

interface FreeLibraryVersionProps {
  /** The version of Audiobookshelf that is offered as an update, if any. */
  newServer?: string
  variant: 'compact' | 'row'
}

/** Under the version of Audiobookshelf: the version of the module, and is it ready for the offered update. */
export default function FreeLibraryVersion({ newServer, variant }: FreeLibraryVersionProps) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const router = useRouter()
  const pathname = usePathname()
  const [mod, setMod] = useState<ModVersion | null>(null)
  const [open, setOpen] = useState(false)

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
  const line = `flex items-center gap-1 mt-1 ${row ? 'text-xs' : 'text-xxs w-full justify-center text-center leading-3'}`
  const version = mod.latest
    ? t(row ? 'FreeLibraryModNew' : 'FreeLibraryModNewShort', { version: mod.latest })
    : t(row ? 'FreeLibraryModVersion' : 'FreeLibraryModShort', { version: mod.version })
  const ready = newServer && mod.servers ? mod.servers.includes(newServer) : null
  const text = (notes: ModVersion['notes']) => (locale.startsWith('ru') ? notes?.ru : notes?.en)

  const showUpdate = () => {
    setOpen(false)
    if (pathname.endsWith('/settings/free-library')) window.dispatchEvent(new Event(SHOW_UPDATE))
    // the window that is closing steps back in the history and would take the new page with it
    else setTimeout(() => router.push(`/settings/free-library${UPDATE_HASH}`), 200)
  }

  return (
    <div cy-id="freeLibraryVersion">
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
        className={`${line} ${mod.latest ? 'text-warning' : 'text-foreground-muted'} hover:text-foreground cursor-pointer underline ${row ? 'text-start' : ''}`}
      >
        {version}
      </button>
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
      <Modal isOpen={open} onClose={() => setOpen(false)}>
        <div className="flex max-h-[calc(100dvh-5rem)] flex-col gap-4 overflow-y-auto p-5 text-base">
          <h2 className="pe-8 text-xl font-semibold">{t('FreeLibraryModVersion', { version: mod.version })}</h2>
          {mod.latest && (
            <div>
              <h3 className="text-warning font-semibold">{t('FreeLibraryModuleNew', { version: mod.latest })}</h3>
              {text(mod.latest_notes) && <p>{text(mod.latest_notes)}</p>}
            </div>
          )}
          {text(mod.notes) && (
            <div>
              <h3 className="font-semibold">{t('FreeLibraryWhatsNew')}</h3>
              <p>{text(mod.notes)}</p>
            </div>
          )}
          {mod.admin && (
            <div>
              <Btn color={mod.latest ? 'bg-success' : undefined} onClick={showUpdate}>
                {t('FreeLibraryOpenUpdate')}
              </Btn>
            </div>
          )}
        </div>
      </Modal>
    </div>
  )
}
