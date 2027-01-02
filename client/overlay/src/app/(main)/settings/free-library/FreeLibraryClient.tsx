'use client'

import Modal from '@/components/modals/Modal'
import Btn from '@/components/ui/Btn'
import MediaIconPicker from '@/components/ui/MediaIconPicker'
import TextInput from '@/components/ui/TextInput'
import ToggleSwitch from '@/components/ui/ToggleSwitch'
import ConfirmDialog, { type ConfirmState } from '@/components/widgets/ConfirmDialog'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import type { TranslationKey } from '@/types/translations'
import { useLocale } from 'next-intl'
import Link from 'next/link'
import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from 'react'
import LibraryFolderChooser from '../libraries/LibraryFolderChooser'
import SettingsContent from '../SettingsContent'
import { SHOW_UPDATE, UPDATE_HASH } from '@/components/free-library/events'
import FreeLibraryIcon from '@/components/free-library/FreeLibraryIcon'
import { withBasePath } from '@/lib/basePath'
import AddonsSection from './AddonsSection'
import ChoiceStep from './ChoiceStep'
import FoldButton from './FoldButton'
import TransfersSection from './TransfersSection'
import BaseProgress, { useUnits } from './BaseProgress'
import {
  type BaseLoad,
  type Choice,
  type ChoicePreview,
  type FreeLibraryCatalog,
  FreeLibraryError,
  type FreeLibraryJob,
  type FreeLibraryState,
  getCatalog,
  getState,
  send,
  upload
} from './freeLibraryApi'

/** The numbers the module knows the steps by, in the order of the page: the library is created when everything is decided. */
const STEPS = [1, 2, 3, 4, 6, 7, 5] as const
const FIXED = [1, 2, 3, 4] as const
/** Step 7 as two separate lines of the settings */
const RATINGS = 71
const STOP_LISTS = 72
/** These have no step: they work as they are */
const VOICES = 73
const SERIES = 74
const RECS = 75

/** Everything is set up: the steps give way to the settings. They come back when the library is deleted. */
const isSettled = (state: FreeLibraryState) => state.has_key && !!state.library_id && !state.library_missing && state.done.includes(5)
const isRunning = (job: FreeLibraryJob | null) => !!job?.stage

interface SwitchRowProps {
  label: string
  help: string
  value: boolean
  onChange: (value: boolean) => void
  disabled?: boolean
  nested?: boolean
}

function SwitchRow({ label, help, value, onChange, disabled, nested }: SwitchRowProps) {
  return (
    <div className={nested ? 'ps-10' : undefined}>
      <ToggleSwitch label={label} value={value} onChange={onChange} disabled={disabled} className="h-auto min-h-10 [&_button]:shrink-0" />
      <p className={mergeClasses('ps-11 text-sm', disabled ? 'text-disabled' : 'text-foreground-muted')}>{help}</p>
    </div>
  )
}

function Note({ icon, children, tone = 'text-success' }: { icon: string; children: ReactNode; tone?: string }) {
  return (
    <p role="status" className="flex items-start gap-2">
      <span className={mergeClasses('material-symbols text-xl', tone)} aria-hidden="true">
        {icon}
      </span>
      <span className="min-w-0 break-words">{children}</span>
    </p>
  )
}

function ProgressBar({ value, label }: { value: number; label: string }) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      className="bg-track-bg h-1.5 w-full overflow-hidden rounded-full"
    >
      <div className="bg-success h-full transition-[width] duration-300" style={{ width: `${value}%` }} />
    </div>
  )
}

export default function FreeLibraryClient() {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const { showToast } = useGlobalToast()
  const fieldId = useId()

  const [state, setState] = useState<FreeLibraryState | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirm, setConfirm] = useState<ConfirmState | null>(null)
  /** Files for the catalog. They are sent after the folder is saved: they go there. */
  const [picked, setPicked] = useState<File[]>([])
  const [choosingFolder, setChoosingFolder] = useState(false)
  const [more, setMore] = useState(true)
  /** the module is being deleted: this page lives until Audiobookshelf restarts without it */
  const [leaving, setLeaving] = useState(false)
  const moduleRef = useRef<HTMLElement>(null)
  const statusRef = useRef<HTMLDivElement>(null)
  /** is the folder on the page good: null while it is being asked */
  const [folder, setFolder] = useState<{ path: string; problem: string | null } | null>(null)

  const [key, setKey] = useState('')
  const [source, setSource] = useState<{ kind: 'url' | 'file'; url: string; file: string; auto: boolean; every: number; path: string } | null>(null)
  /** files that go to the server from this page */
  const [sending, setSending] = useState<BaseLoad | null>(null)
  const sendingRef = useRef<AbortController | null>(null)
  const filesRef = useRef<HTMLInputElement>(null)
  const [library, setLibrary] = useState<FreeLibraryState['library'] | null>(null)
  const [download, setDownload] = useState<FreeLibraryState['download'] | null>(null)
  const [extras, setExtras] = useState<FreeLibraryState['extras'] | null>(null)
  const [oneCard, setOneCard] = useState(true)
  const [nestedSeries, setNestedSeries] = useState(true)
  const [catalog, setCatalog] = useState<FreeLibraryCatalog | null>(null)
  const [choice, setChoice] = useState<Choice | null>(null)
  const started = useRef(false)
  const wasSettled = useRef(false)
  const loadedVersion = useRef('')

  const number = useCallback((value: number, digits = 0) => new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value), [locale])
  const formatSize = useCallback(
    (mb: number) => {
      if (mb >= 1000) return t('FreeLibraryGigabytes', { n: number(mb / 1000, 1) })
      return mb > 0 && mb < 1 ? t('FreeLibraryKilobytes', { n: number(mb * 1000) }) : t('FreeLibraryMegabytes', { n: number(mb, mb < 10 ? 1 : 0) })
    },
    [number, t]
  )
  const formatTime = (seconds: number) => new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(seconds * 1000)
  const units = useUnits()
  const errorText = useCallback(
    (code: string, params: Record<string, string | number> = {}) => {
      const known = t(`FreeLibraryError_${code}` as TranslationKey, params)
      return known.startsWith('FreeLibraryError_') ? t('FreeLibraryError_internal') : known
    },
    [t]
  )

  const take = useCallback((next: FreeLibraryState) => {
    // a new module version may bring a new page as well
    if (loadedVersion.current && loadedVersion.current !== next.module.version) return window.location.reload()
    loadedVersion.current = next.module.version
    setState(next)
    setFailure(null)
    const settled = isSettled(next)
    const again = wasSettled.current && !settled // the library was deleted: the steps start over
    wasSettled.current = settled
    if (!started.current || again) {
      started.current = true
      const coming = next.base // it is not saved as the source until it has come
      setSource({
        kind: coming?.kind ?? next.source.kind,
        url: coming?.kind === 'url' ? coming.url : next.source.url,
        file: coming?.kind === 'file' && coming.url !== 'up' ? coming.url : '',
        auto: next.source.auto_new,
        every: next.source.every,
        path: next.path
      })
      setLibrary(next.library)
      setDownload(next.download)
      setExtras(next.extras)
      setOneCard(next.one_card)
      setNestedSeries(next.nested_series)
      setOpen(STEPS.find((n) => !next.done.includes(n)) ?? null)
    }
  }, [])

  const refresh = useCallback(async () => {
    try {
      take(await getState())
    } catch (error) {
      setFailure(error instanceof FreeLibraryError ? error.code : 'internal')
    }
  }, [take])

  const loadingBase = state?.base?.state === 'run'
  const active = isRunning(state?.job ?? null) || !!state?.base || !!state?.loading || !!state?.module.asked || (state?.counts.waiting ?? 0) > 0
  useEffect(() => {
    const first = setTimeout(refresh, 0)
    const timer = setInterval(refresh, loadingBase ? 1000 : active || failure ? 2000 : 10000)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [refresh, active, failure, loadingBase])

  const catalogVersion = state?.catalog?.version
  useEffect(() => {
    if (!catalogVersion) return
    let stale = false
    getCatalog(locale)
      .then((loaded) => {
        if (stale) return
        setCatalog(loaded)
        setChoice(loaded.sel)
      })
      .catch((error) => console.error('Failed to load the catalog', error))
    return () => {
      stale = true
    }
  }, [catalogVersion, locale])

  // the folder is checked while it is being chosen, not after the button
  const folderPath = source?.path.trim() ?? ''
  const askFolder = !!folderPath && !!state?.has_key && !state.library_id
  useEffect(() => {
    if (!askFolder) return
    let stale = false
    const timer = setTimeout(() => {
      send<null>('folder', { path: folderPath })
        .then(() => !stale && setFolder({ path: folderPath, problem: null }))
        .catch((error) => {
          const { code, params } = error instanceof FreeLibraryError ? error : new FreeLibraryError('internal')
          if (!stale) setFolder({ path: folderPath, problem: errorText(code, params) })
        })
    }, 400)
    return () => {
      stale = true
      clearTimeout(timer)
    }
  }, [askFolder, folderPath, errorText])

  // the library is being made: show how it goes, if it is not on the screen
  const building = state?.job?.kind === 'build' && isRunning(state.job)
  useEffect(() => {
    if (building) statusRef.current?.scrollIntoView({ block: 'nearest' })
  }, [building])

  // "what version is it" at the bottom of the menu leads here
  const ready = !!state
  useEffect(() => {
    if (!ready) return
    const show = () => setTimeout(() => moduleRef.current?.scrollIntoView({ block: 'center' }), 100)
    if (window.location.hash === UPDATE_HASH) show()
    window.addEventListener(SHOW_UPDATE, show)
    return () => window.removeEventListener(SHOW_UPDATE, show)
  }, [ready])

  // the module is gone when its address is not known any more; a restarting server or a proxy before it answers 5xx or nothing
  useEffect(() => {
    if (!leaving) return
    const timer = setInterval(async () => {
      try {
        const response = await fetch(withBasePath('/internal-api/free-library/state'), { cache: 'no-store' })
        if (response.status === 404) window.location.href = withBasePath('/')
      } catch {
        // restarting
      }
    }, 2000)
    return () => clearInterval(timer)
  }, [leaving])
  const leaveFailed = state?.job?.kind === 'leave' && !!state.job.error

  /** Runs a command; returns false when it was refused. */
  const run = async (action: () => Promise<FreeLibraryState>): Promise<boolean> => {
    setBusy(true)
    try {
      take(await action())
      return true
    } catch (error) {
      const { code, params } = error instanceof FreeLibraryError ? error : new FreeLibraryError('internal')
      showToast(errorText(code, params), { type: 'error' })
      return false
    } finally {
      setBusy(false)
    }
  }
  const settled = !!state && isSettled(state)
  const goOn = async (step: number, action: () => Promise<FreeLibraryState>) => {
    if (!(await run(action))) return
    if (settled) showToast(t('FreeLibrarySaved'), { type: 'success' })
    else showStep(STEPS[STEPS.indexOf(step as (typeof STEPS)[number]) + 1] ?? null)
  }
  /** The next step from its beginning: the one before it has just folded, and the page has moved. */
  const showStep = (step: number | null) => {
    setOpen(step)
    setTimeout(() => document.getElementById(`${fieldId}-${step}`)?.closest('li')?.scrollIntoView({ block: 'start' }), 50)
  }

  if (!state || !source || !library || !download || !extras) {
    return (
      <SettingsContent icon={<FreeLibraryIcon className="size-6" />} title={t('HeaderFreeLibrary')}>
        {failure ? (
          <Note icon="error" tone="text-error">
            {errorText(failure)}
          </Note>
        ) : (
          <p role="status">{t('MessageLoading')}</p>
        )}
      </SettingsContent>
    )
  }

  if (leaving && !leaveFailed) {
    return (
      <SettingsContent icon={<FreeLibraryIcon className="size-6" />} title={t('HeaderFreeLibrary')}>
        <Note icon="hourglass_top" tone="text-foreground-muted">
          {t('FreeLibraryLeaving')}
        </Note>
      </SettingsContent>
    )
  }

  const job = state.job
  const running = isRunning(job)
  const chosenBooks = catalog && choice ? countChosen(catalog, choice) : null

  const saveChoice = async () => {
    if (!choice) return
    if (!state.library_id) return goOn(4, () => send('choice', choice))
    setBusy(true)
    let preview: ChoicePreview
    try {
      preview = await send<ChoicePreview>('preview', choice)
    } catch (error) {
      showToast(errorText(error instanceof FreeLibraryError ? error.code : 'internal'), { type: 'error' })
      return
    } finally {
      setBusy(false)
    }
    if (!preview.remove) return goOn(4, () => send('choice', choice))
    setConfirm({
      isOpen: true,
      message: t('FreeLibraryConfirmRemove', { add: preview.add, remove: preview.remove, audio: preview.remove_audio }),
      yesButtonText: t('FreeLibraryApply'),
      yesButtonClassName: 'bg-error text-error-foreground',
      onConfirm: () => {
        setConfirm(null)
        goOn(4, () => send('choice', choice))
      }
    })
  }

  const applySource = () =>
    send('source', {
      kind: source.kind,
      url: source.url,
      file: source.kind === 'file' && !picked.length ? source.file : '',
      auto_new: source.auto,
      every: source.every || 1,
      path: source.path,
      again: state.source.error !== null
    })
  /** Everything on this step is as it is on the server, and the catalog is loaded. */
  const base = sending ?? state.base
  const sourceApplied =
    !!state.catalog &&
    !base &&
    !picked.length &&
    state.source.kind === source.kind &&
    (source.kind === 'url' ? state.source.url === source.url.trim() : !source.file.trim()) &&
    state.path === folderPath
  /** The same is being loaded already or waits for its own buttons, and nothing else was changed. */
  const sourceLoading =
    !!base && (source.kind === 'url' ? base.url === source.url.trim() : !source.file.trim() || base.url === source.file.trim()) && state.path === folderPath
  const saveSource = async () => {
    if (source.kind === 'file' && picked.length) return void ((await run(applySource)) && sendFiles(picked))
    if (settled) return goOn(2, applySource)
    if (sourceApplied && state.source.auto_new === source.auto && state.source.every === (source.every || 1)) return showStep(3)
    await run(applySource)
  }

  const sendFiles = async (files: File[]) => {
    if (!files.length) return
    const total = files.reduce((sum, { size }) => sum + size, 0)
    const started = Date.now()
    let first = -1
    const line: [number, number][] = []
    const show = (done: number, more: Partial<BaseLoad> = {}) => {
      if (first < 0) first = done
      line.push([Date.now(), done])
      while (line.length > 2 && line[0][0] < Date.now() - 20_000) line.shift()
      const speed = line.length > 1 ? (1000 * (done - line[0][1])) / Math.max(1, Date.now() - line[0][0]) : 0
      setSending({
        state: 'run',
        stage: 'upload',
        done,
        total,
        speed,
        eta: speed > 1000 && Date.now() - started > 3000 ? (total - done) / speed : null,
        seconds: (Date.now() - started) / 1000,
        peers: null,
        parts: null,
        reused: 0,
        error: null,
        at: null,
        url: 'up',
        kind: 'file',
        ...more
      })
    }
    const abort = new AbortController()
    sendingRef.current = abort
    let sent = 0
    show(0)
    try {
      take(await upload(files, (done) => show((sent = done)), abort.signal))
      setSending(null)
      setPicked([])
    } catch (error) {
      const { code, params } = error instanceof FreeLibraryError ? error : new FreeLibraryError('internal')
      if (abort.signal.aborted) setSending(null)
      else show(sent, { state: 'failed', error: code, params, speed: 0, eta: null })
    }
    sendingRef.current = null
  }
  const pickFiles = () => filesRef.current?.click()

  const sourceProblems = [
    source.kind === 'url' && source.auto && !(source.every >= 1 && source.every <= 168) && t('FreeLibraryError_bad_hours'),
    source.kind === 'url'
      ? !source.url.trim() && t('FreeLibraryNeedLink')
      : !state.catalog && !base && !source.file.trim() && !picked.length && t('FreeLibraryNeedFile'),
    !folderPath ? t('FreeLibraryNeedFolder') : askFolder && folder?.path === folderPath && folder.problem
  ].filter((problem) => typeof problem === 'string')
  const buildProblems = [!state.has_key && errorText('no_key'), !state.catalog && errorText('no_catalog'), !state.path && errorText('no_folder')].filter(
    (problem) => typeof problem === 'string'
  )

  const summaries: Record<number, string> = {
    1: state.has_key ? t('FreeLibraryKeyReady', { user: state.key_user ?? '' }) : t('FreeLibraryStep1Help'),
    2: state.catalog
      ? t('FreeLibraryCatalogLine', { name: state.catalog.name ?? '', version: state.catalog.version, voices: state.catalog.voices }) +
        (state.catalog.covers ? `, ${t('FreeLibraryCoversCount', { count: state.catalog.covers })}` : '')
      : t('FreeLibraryStep2Help'),
    3: t('FreeLibraryLibraryLine', { name: library.name, percent: library.percent }),
    4: chosenBooks === null ? t('FreeLibraryStep4Help') : t('FreeLibraryChosenShort', { books: chosenBooks.books, voices: chosenBooks.voices }),
    5: state.library_missing
      ? t('FreeLibraryLibraryMissing')
      : building
        ? t(state.done.includes(5) ? 'FreeLibraryRebuilding' : 'FreeLibraryBuilding')
        : state.library_id
          ? t('FreeLibraryLibraryReady', { n: state.counts.n })
          : t('FreeLibraryStep5Help'),
    6: download.all
      ? download.fresh
        ? t('FreeLibraryModeAllFresh')
        : t('FreeLibraryModeAll')
      : download.listen
        ? t('FreeLibraryModeListen')
        : t('FreeLibraryModeOff'),
    7: t('FreeLibraryStep7Help')
  }

  const askRemoveLibrary = () =>
    setConfirm({
      isOpen: true,
      message: (
        <>
          <p>{t('FreeLibraryRemoveLibraryConfirm', { name: state.library.name, n: state.counts.n, audio: state.counts.audio })}</p>
          <p className="text-foreground-muted mt-2 text-base">{t('FreeLibraryRemoveLibraryKeeps')}</p>
        </>
      ),
      yesButtonText: t('FreeLibraryRemoveLibrary'),
      yesButtonClassName: 'bg-error text-error-foreground',
      onConfirm: () => {
        setConfirm(null)
        void run(() => send('remove-library'))
      }
    })

  const askRemoveBase = () =>
    setConfirm({
      isOpen: true,
      message: (
        <>
          <p>
            {t('FreeLibraryRemoveBaseConfirm', { name: state.catalog?.name ?? '' })}{' '}
            {state.library_id && t('FreeLibraryRemoveBaseLibrary', { name: state.library.name, n: state.counts.n, audio: state.counts.audio })}
          </p>
          <p className="text-foreground-muted mt-2 text-base">{t('FreeLibraryRemoveBaseKeeps')}</p>
        </>
      ),
      yesButtonText: t('FreeLibraryRemoveBase'),
      yesButtonClassName: 'bg-error text-error-foreground',
      onConfirm: () => {
        setConfirm(null)
        void run(() => send('remove-base'))
      }
    })

  const askLeave = () =>
    setConfirm({
      isOpen: true,
      message: (
        <>
          <p>{t('FreeLibraryLeaveConfirm')}</p>
          <p className="text-foreground-muted mt-2 text-base">{t('FreeLibraryLeaveKeeps')}</p>
        </>
      ),
      checkboxLabel: t('FreeLibraryLeaveEverything'),
      yesButtonText: t('FreeLibraryLeave'),
      yesButtonClassName: 'bg-error text-error-foreground',
      onConfirm: (everything) => {
        setConfirm(null)
        void run(() => send('leave', { everything: !!everything })).then((done) => done && setLeaving(true))
      }
    })

  const libraryFields = (
    <>
      <TextInput label={t('LabelName')} value={library.name} onChange={(name) => setLibrary({ ...library, name })} />
      <MediaIconPicker value={library.icon} onChange={(icon) => setLibrary({ ...library, icon })} />
      <ToggleSwitch label={t('FreeLibrarySquareCovers')} value={library.square} onChange={(square) => setLibrary({ ...library, square })} />
      <ToggleSwitch label={t('FreeLibraryHideSingle')} value={library.hide_single} onChange={(hide_single) => setLibrary({ ...library, hide_single })} />
      <ToggleSwitch label={t('FreeLibraryLaterOnly')} value={library.later_only} onChange={(later_only) => setLibrary({ ...library, later_only })} />
      <TextInput
        label={t('FreeLibraryPercent')}
        type="number"
        min={50}
        max={100}
        value={library.percent}
        onChange={(percent) => setLibrary({ ...library, percent: Number(percent) })}
        wrapperClassName="max-w-32"
      />
    </>
  )
  const libraryProblems = library.name.trim() ? [] : [t('FreeLibraryNeedName')]

  const ratingFields = (
    <>
      <SwitchRow
        label={t('FreeLibraryRatings')}
        help={t('FreeLibraryRatingsHelp')}
        value={extras.ratings}
        onChange={(ratings) => setExtras({ ...extras, ratings, community: ratings, own: ratings })}
      />
      <SwitchRow
        nested
        label={t('FreeLibraryCommunity')}
        help={t('FreeLibraryCommunityHelp')}
        value={extras.community}
        disabled={!extras.ratings}
        onChange={(community) => setExtras({ ...extras, community })}
      />
      <SwitchRow
        nested
        label={t('FreeLibraryOwnRatings')}
        help={t('FreeLibraryOwnRatingsHelp')}
        value={extras.own}
        disabled={!extras.ratings}
        onChange={(own) => setExtras({ ...extras, own })}
      />
    </>
  )
  const stopFields = (['stops_common', 'stops_own'] as const).map((list) => (
    <div key={list}>
      <SwitchRow
        label={t(`FreeLibrary_${list}`)}
        help={t(`FreeLibrary_${list}_help`)}
        value={extras[list]}
        onChange={(on) => setExtras({ ...extras, [list]: on })}
      />
      {settled && state.extras[list] && (
        <Link href={`/account/free-library${list === 'stops_common' ? '?list=common' : ''}`} className="link-underline ms-11 mt-1 inline-block text-sm">
          {t(`FreeLibrary_${list}_open`)}
        </Link>
      )}
    </div>
  ))
  const recsField = (
    <SwitchRow label={t('FreeLibraryRecs')} help={t('FreeLibraryRecsHelp')} value={extras.recs} onChange={(recs) => setExtras({ ...extras, recs })} />
  )
  /** Ratings and stop lists are saved together on the server, but each card saves only its own part. */
  const saveExtras = (...names: (keyof FreeLibraryState['extras'])[]) =>
    goOn(7, () => send('extras', { ...state.extras, ...Object.fromEntries(names.map((name) => [name, extras[name]])) }))

  const tellBase = (what: 'pause' | 'go' | 'forget') => run(() => send('base', { do: what }))
  const baseProgress = base && (
    <BaseProgress
      base={base}
      errorText={errorText}
      busy={busy}
      fromPage={!!sending}
      onPause={() => (sending ? sendingRef.current?.abort() : void tellBase('pause'))}
      onGo={() => (base.url === 'up' && base.state === 'failed' ? (picked.length ? void sendFiles(picked) : pickFiles()) : void tellBase('go'))}
      onForget={() => {
        const forget = () => {
          setConfirm(null)
          setSending(null)
          void tellBase('forget')
        }
        if (!base.done) return forget()
        setConfirm({
          isOpen: true,
          message: t('FreeLibraryBaseForgetAsk', { size: units.size(base.done) }),
          yesButtonText: t('FreeLibraryBaseForget'),
          yesButtonClassName: 'bg-error text-error-foreground',
          onConfirm: forget
        })
      }}
    />
  )

  const content: Record<number, ReactNode> = {
    1: (
      <>
        <p>{t('FreeLibraryKeyText')}</p>
        <div className="flex flex-wrap items-end gap-3">
          <Btn onClick={() => run(() => send('key'))} loading={busy} className="gap-2 px-4">
            <span className="material-symbols text-xl" aria-hidden="true">
              key
            </span>
            {t(state.has_key ? 'FreeLibraryNewKey' : 'FreeLibraryCreateKey')}
          </Btn>
          <div className="min-w-64 grow">
            <TextInput label={t('FreeLibraryOwnKey')} type="password" autocomplete="off" value={key} onChange={setKey} />
          </div>
        </div>
        {state.has_key && (
          <Note icon="check_circle">
            {t('FreeLibraryKeyReady', { user: state.key_user ?? '' })}
            <span className="text-foreground-muted block text-sm">{t('FreeLibraryNewKeyHelp')}</span>
          </Note>
        )}
        <Next
          label={settled ? t('ButtonSave') : undefined}
          disabled={settled && !key.trim()}
          problems={!key.trim() && !state.has_key ? [t('FreeLibraryNeedKey')] : []}
          busy={busy}
          onClick={() => (key.trim() ? goOn(1, () => send('key', { key })) : showStep(2))}
        />
      </>
    ),
    2: (
      <>
        <div className="flex min-w-0 flex-col gap-3">
          <div role="group" aria-label={t('FreeLibraryStep2')} className="flex flex-wrap gap-2">
            {(['url', 'file'] as const).map((kind) => (
              <button
                key={kind}
                type="button"
                aria-pressed={source.kind === kind}
                onClick={() => setSource({ ...source, kind })}
                className={mergeClasses(
                  'border-border flex h-10 cursor-pointer items-center gap-2 rounded-md border px-4',
                  source.kind === kind ? 'bg-button-selected-bg' : 'bg-primary'
                )}
              >
                <span className="material-symbols text-xl" aria-hidden="true">
                  {kind === 'url' ? 'link' : 'upload_file'}
                </span>
                {kind === 'url' ? t('FreeLibraryByLink') : t('FreeLibraryByFile')}
              </button>
            ))}
          </div>
          {source.kind === 'url' ? (
            <>
              <TextInput
                label={t('FreeLibraryLink')}
                value={source.url}
                onChange={(url) => setSource({ ...source, url })}
                placeholder="https://…/catalog.tar"
                trimWhitespace
              />
              <p className="text-foreground-muted text-sm">{t('FreeLibraryLinkHelp')}</p>
              <SwitchRow
                label={t('FreeLibraryAutoNew')}
                help={t('FreeLibraryAutoNewHelp')}
                value={source.auto}
                onChange={(auto) => setSource({ ...source, auto })}
              />
              {source.auto && (
                <div className="ps-11">
                  <TextInput
                    label={t('FreeLibraryEvery')}
                    type="number"
                    min={1}
                    max={168}
                    value={source.every || ''}
                    onChange={(hours) => setSource({ ...source, every: Math.round(Number(hours)) })}
                    wrapperClassName="max-w-56"
                  />
                </div>
              )}
            </>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-3">
                <input
                  ref={filesRef}
                  type="file"
                  multiple
                  accept=".sqlite,.gz,.tar,.json,.sig"
                  className="hidden"
                  tabIndex={-1}
                  aria-label={t('FreeLibraryPickFile')}
                  onChange={(event) => {
                    const files = Array.from(event.target.files ?? [])
                    event.target.value = '' // the same file can be chosen again
                    if (!files.length) return
                    setPicked(files)
                    setSending(null)
                    setSource({ ...source, file: '' })
                  }}
                />
                <Btn onClick={pickFiles} disabled={!!sending && sending.state === 'run'} className="gap-2 px-4">
                  <span className="material-symbols text-xl" aria-hidden="true">
                    upload_file
                  </span>
                  {t('FreeLibraryPickFile')}
                </Btn>
                <span className="text-foreground-muted min-w-0 flex-1 basis-48 text-sm break-words">
                  {picked.length
                    ? t('FreeLibraryPicked', { count: picked.length, size: units.size(picked.reduce((sum, { size }) => sum + size, 0)) })
                    : (state.source.file ?? t('FreeLibraryFileHelp'))}
                </span>
              </div>
              <TextInput
                label={t('FreeLibraryServerFile')}
                value={source.file}
                onChange={(file) => {
                  setPicked([])
                  setSource({ ...source, file })
                }}
                placeholder="/data/catalog"
                trimWhitespace
              />
              <p className="text-foreground-muted -mt-1 text-sm">{t('FreeLibraryServerFileHelp')}</p>
            </>
          )}
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-64 grow">
            <TextInput
              label={t('FreeLibraryFolder')}
              value={source.path}
              onChange={(path) => setSource({ ...source, path })}
              disabled={!!state.library_id}
              placeholder="/audiobooks/free-library"
              trimWhitespace
            />
          </div>
          <Btn onClick={() => setChoosingFolder(true)} disabled={!!state.library_id || !state.has_key} className="gap-2 px-4">
            <span className="material-symbols text-xl" aria-hidden="true">
              folder_open
            </span>
            {t('FreeLibraryPickFolder')}
          </Btn>
        </div>
        {!state.library_id && (
          <p className="text-foreground-muted -mt-2 text-sm">
            <strong className="text-warning font-semibold">{t('FreeLibraryFolderEmpty')}</strong> {t('FreeLibraryFolderHelp')}
          </p>
        )}
        {askFolder && folder?.path === folderPath && !folder.problem && <Note icon="check_circle">{t('FreeLibraryFolderGood')}</Note>}
        {base && baseProgress}
        {!base && state.catalog && (
          <Note icon="check_circle">
            {t('FreeLibraryBaseReady', { name: state.catalog.name ?? '', version: state.catalog.version })}
            {state.last_base && state.last_base.got > 0 && (
              <span className="text-foreground-muted block text-sm">
                {t('FreeLibraryBaseStats', { size: units.size(state.last_base.got), time: units.time(state.last_base.seconds) })}
                {state.last_base.reused > 0 && ` ${t('FreeLibraryBaseStatsReused', { size: units.size(state.last_base.reused) })}`}
              </span>
            )}
          </Note>
        )}
        {state.source.checked && !base && (
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-foreground-muted">{t('FreeLibraryChecked', { time: formatTime(state.source.checked) })}</span>
            {state.source.kind === 'url' && state.source.url && (
              <Btn size="small" onClick={() => run(() => send('check'))} disabled={busy || !!base}>
                {t('FreeLibraryCheckNow')}
              </Btn>
            )}
          </div>
        )}
        {state.pending && (
          <div className="border-border flex flex-col gap-2 rounded-md border p-3">
            <p>{t('FreeLibraryPending', state.pending)}</p>
            <div>
              <Btn size="small" color="bg-success" onClick={() => run(() => send('apply'))} disabled={busy || running}>
                {t('FreeLibraryApplyUpdate')}
              </Btn>
            </div>
          </div>
        )}
        {state.catalog && (
          <div className="flex flex-col items-start gap-1">
            <Btn size="small" disabled={busy || running} onClick={askRemoveBase} className="text-error! gap-2 px-4">
              <span className="material-symbols text-xl" aria-hidden="true">
                delete
              </span>
              {t('FreeLibraryRemoveBase')}
            </Btn>
            <p className="text-foreground-muted text-sm">{t('FreeLibraryRemoveBaseHelp')}</p>
          </div>
        )}
        <Next
          label={picked.length ? t('FreeLibraryApply') : settled ? t('ButtonSave') : sourceApplied ? undefined : t('FreeLibraryApply')}
          problems={sourceProblems}
          disabled={(askFolder && folder?.path !== folderPath) || (sourceLoading && !picked.length) || (sending?.state === 'run' && source.kind === 'file')}
          busy={busy}
          onClick={saveSource}
        />
      </>
    ),
    3: (
      <>
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          <div className="flex flex-col gap-3">
            <h3 className="font-semibold">{t('FreeLibraryYouDecide')}</h3>
            {libraryFields}
          </div>
          <div className="flex flex-col gap-3">
            <h3 className="font-semibold">{t('FreeLibraryWeSet')}</h3>
            {FIXED.map((n) => (
              <Note key={n} icon="check">
                {t(`FreeLibraryFixed${n}`)}
                <span className="text-foreground-muted block text-sm">{t(`FreeLibraryFixed${n}Help`)}</span>
              </Note>
            ))}
          </div>
        </div>
        <Next problems={libraryProblems} busy={busy} onClick={() => goOn(3, () => send('library', library))} />
      </>
    ),
    4:
      catalog && choice && chosenBooks ? (
        <>
          <ChoiceStep catalog={catalog} choice={choice} chosen={chosenBooks} onChange={setChoice} formatSize={formatSize} />
          <Next
            problems={chosenBooks.books ? [] : [t('FreeLibraryChosenNothing')]}
            waits={running}
            busy={busy}
            onClick={saveChoice}
            label={state.library_id ? t('FreeLibraryApply') : undefined}
          />
        </>
      ) : (
        <p>{state.catalog ? t('MessageLoading') : t('FreeLibraryError_no_catalog')}</p>
      ),
    5: (
      <>
        <dl className="grid grid-cols-[max-content_1fr] gap-x-5 gap-y-1">
          <dt className="text-foreground-muted">{t('FreeLibraryRowLibrary')}</dt>
          <dd className="min-w-0 break-words">{state.library.name}</dd>
          <dt className="text-foreground-muted">{t('FreeLibraryRowFolder')}</dt>
          <dd className="min-w-0 break-words">{state.path || t('FreeLibraryError_no_folder')}</dd>
          <dt className="text-foreground-muted">{t('FreeLibraryRowContent')}</dt>
          <dd>{chosenBooks ? t('FreeLibraryChosenShort', { books: chosenBooks.books, voices: chosenBooks.voices }) : '—'}</dd>
        </dl>
        <p>
          {t('FreeLibraryBuildText')} {t(state.download.all ? 'FreeLibraryThenAll' : state.download.listen ? 'FreeLibraryThenListen' : 'FreeLibraryThenHand')}
        </p>
        {state.library_id && !running && (
          <Note icon="check_circle">
            {t('FreeLibraryLibraryReady', { n: state.counts.n })}{' '}
            <Link href={`/library/${state.library_id}`} className="underline">
              {t('FreeLibraryOpenLibrary')}
            </Link>
          </Note>
        )}
        <Next
          label={state.library_id ? t('FreeLibraryRebuild') : t('FreeLibraryBuild')}
          waits={running}
          problems={buildProblems}
          busy={busy}
          onClick={() => goOn(5, () => send('build'))}
        />
      </>
    ),
    6: (
      <>
        <SwitchRow
          label={t('FreeLibraryAll')}
          help={chosenBooks ? t('FreeLibraryAllHelp', { size: formatSize(chosenBooks.megabytes) }) : ''}
          value={download.all}
          onChange={(all) => setDownload({ ...download, all, fresh: all && download.fresh })}
        />
        <SwitchRow
          label={t('FreeLibraryFresh')}
          help={download.all ? t('FreeLibraryFreshHelp') : t('FreeLibraryFreshOff')}
          value={download.fresh}
          disabled={!download.all}
          onChange={(fresh) => setDownload({ ...download, fresh, listen: !fresh && download.listen })}
        />
        <SwitchRow
          label={t('FreeLibraryListen')}
          help={download.fresh ? t('FreeLibraryListenOff') : t('FreeLibraryListenHelp')}
          value={download.listen}
          disabled={download.fresh}
          onChange={(listen) => setDownload({ ...download, listen })}
        />
        <SwitchRow
          label={t('FreeLibraryTexts')}
          help={t(state.catalog?.texts ? 'FreeLibraryTextsHelp' : 'FreeLibraryTextsNone')}
          value={download.texts}
          onChange={(texts) => setDownload({ ...download, texts })}
        />
        <SwitchRow
          label={t('FreeLibraryNight')}
          help={t('FreeLibraryNightHelp')}
          value={download.night}
          onChange={(night) => setDownload({ ...download, night })}
        />
        {download.night && (
          <div className="flex flex-wrap items-end gap-3 ps-11">
            <TextInput
              label={t('FreeLibraryNightHour')}
              type="number"
              min={0}
              max={23}
              value={Number.isNaN(download.night_hour) ? '' : download.night_hour}
              onChange={(hour) => setDownload({ ...download, night_hour: String(hour).trim() === '' ? NaN : Math.round(Number(hour)) })}
              wrapperClassName="max-w-32"
            />
            <span className="text-foreground-muted py-2">{t('FreeLibraryNightClock', { time: state.clock })}</span>
          </div>
        )}
        <SwitchRow
          label={t('FreeLibrarySpace')}
          help={t('FreeLibrarySpaceHelp')}
          value={download.space}
          onChange={(space) => setDownload({ ...download, space })}
        />
        {download.space && (
          <div className="flex flex-wrap items-end gap-3 ps-11">
            <TextInput
              label={t('FreeLibraryMinFree')}
              type="number"
              min={1}
              value={download.min_free_gb}
              onChange={(gb) => setDownload({ ...download, min_free_gb: Number(gb) })}
              wrapperClassName="max-w-32"
            />
            {state.disk && (
              <span className="text-foreground-muted py-2">{t('FreeLibraryDisk', { free: number(state.disk.free, 1), total: number(state.disk.total) })}</span>
            )}
          </div>
        )}
        <Next
          label={state.library_id ? t('ButtonSave') : undefined}
          busy={busy}
          problems={[
            download.space && !(download.min_free_gb >= 1) && t('FreeLibraryNeedSpace'),
            download.night && !(download.night_hour >= 0 && download.night_hour <= 23) && t('FreeLibraryNeedHour')
          ].filter((problem) => typeof problem === 'string')}
          onClick={() => goOn(6, () => send('download', download))}
        />
      </>
    ),
    7: (
      <>
        {ratingFields}
        {recsField}
        {stopFields}
        <Next label={state.library_id ? t('ButtonSave') : undefined} busy={busy} waits={running} onClick={() => goOn(7, () => send('extras', extras))} />
      </>
    )
  }

  const jobPercent = job?.total ? Math.min(100, Math.round((100 * (job.done ?? 0)) / job.total)) : 0

  const status = (failure ||
    running ||
    (base && open !== 2) ||
    job?.error ||
    job?.again ||
    state.module.available ||
    !state.supported ||
    state.low_space ||
    state.counts.failed > 0 ||
    state.library_id) && (
    <div ref={statusRef} cy-id="freeLibraryStatus" className="border-border bg-primary/40 mb-5 flex flex-col gap-3 rounded-md border p-3">
      {failure && (
        <Note icon="error" tone="text-error">
          {errorText(failure)}
        </Note>
      )}
      {open !== 2 && baseProgress}
      {running && job && !(loadingBase && job.kind === 'link') && (
        <div className="flex flex-col gap-1.5">
          <p role="status">{t(`FreeLibraryStage_${job.stage}` as TranslationKey, { done: job.done ?? 0, total: job.total ?? 0 })}</p>
          <ProgressBar value={jobPercent} label={t('FreeLibraryProgress')} />
        </div>
      )}
      {job?.again && (
        <div className="flex flex-col gap-2">
          <Note icon="schedule" tone="text-warning">
            {t('FreeLibraryInterrupted', { why: job.why ? errorText(job.why, job.params) : '', time: formatTime(job.again) })}
          </Note>
          {!!job.total && <ProgressBar value={jobPercent} label={t('FreeLibraryProgress')} />}
          <div className="flex flex-wrap gap-2">
            <Btn size="small" color="bg-success" onClick={() => run(() => send('job', { do: 'go' }))} disabled={busy}>
              {t('FreeLibraryGoOnNow')}
            </Btn>
            <Btn size="small" onClick={() => run(() => send('job', { do: 'stop' }))} disabled={busy}>
              {t('FreeLibraryStopJob')}
            </Btn>
          </div>
        </div>
      )}
      {job?.error && (
        <Note icon="error" tone="text-error">
          {errorText(job.error, job.params)}
        </Note>
      )}
      {state.library_id && (
        <p>
          {state.counts.n > 0 && `${t('FreeLibraryDownloaded', { audio: state.counts.audio, n: state.counts.n })} `}
          {state.texts.total > 0 && t('FreeLibraryTextsDownloaded', { here: state.texts.here, n: state.texts.total })}
          {state.disk && (
            <span className="text-foreground-muted"> {t('FreeLibraryDisk', { free: number(state.disk.free, 1), total: number(state.disk.total) })}</span>
          )}
        </p>
      )}
      {!settled && state.module.available && state.module.latest && (
        <Note icon="new_releases" tone="text-warning">
          {t('FreeLibraryModuleNew', { version: state.module.latest })}{' '}
          <button type="button" onClick={() => window.dispatchEvent(new Event(SHOW_UPDATE))} className="cursor-pointer underline">
            {t('FreeLibraryOpenUpdate')}
          </button>
        </Note>
      )}
      {!state.supported && (
        <Note icon="error" tone="text-error">
          {errorText('unsupported')}
        </Note>
      )}
      {state.low_space && (
        <Note icon="hard_drive" tone="text-warning">
          {t('FreeLibraryLowSpace', {
            need: formatSize(state.low_space.need),
            free: formatSize(state.low_space.free),
            reserve: formatSize(state.low_space.reserve)
          })}
        </Note>
      )}
      {state.counts.failed > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <Note icon="warning" tone="text-warning">
            {t('FreeLibraryFailed', { n: state.counts.failed })}
          </Note>
          <Btn size="small" onClick={() => run(() => send('retry'))} disabled={busy}>
            {t('FreeLibraryRetry')}
          </Btn>
        </div>
      )}
    </div>
  )

  /** After the installation: one line for every kind of settings, opened by a press. */
  const row = (id: number, icon: string, title: string, summary: string, children: ReactNode) => (
    <section key={id} className="border-border border-t py-2">
      <FoldButton
        icon={icon}
        title={title}
        summary={summary}
        open={open === id}
        controls={`${fieldId}-${id}`}
        onClick={() => setOpen(open === id ? null : id)}
      />
      {open === id && (
        <div id={`${fieldId}-${id}`} className="border-border bg-primary/40 my-2 flex flex-col gap-4 rounded-md border p-3 sm:p-4">
          {children}
        </div>
      )}
    </section>
  )

  const steps = (
    <ol>
      {STEPS.map((n, index) => {
        const done = state.done.includes(n)
        const isOpen = open === n
        return (
          <li key={n} className="flex scroll-mt-3 gap-3">
            <div aria-hidden="true" className="flex w-8 shrink-0 flex-col items-center">
              <div
                className={mergeClasses(
                  'flex h-8 w-8 items-center justify-center rounded-full border-2 font-semibold',
                  done ? 'border-success bg-darkgreen text-white' : isOpen ? 'border-success bg-primary' : 'border-foreground-subdued bg-primary'
                )}
              >
                {done ? <span className="material-symbols text-xl">check</span> : index + 1}
              </div>
              {index < STEPS.length - 1 && <div className={mergeClasses('w-0.5 grow', done ? 'bg-success' : 'bg-border')} />}
            </div>
            <section className="min-w-0 grow pb-4">
              <h2>
                <button
                  type="button"
                  aria-expanded={isOpen}
                  aria-controls={`${fieldId}-${n}`}
                  onClick={() => setOpen(isOpen ? null : n)}
                  className="hover:bg-table-row-bg-hover -mt-1 flex min-h-11 w-full cursor-pointer items-center gap-3 rounded-md px-2 py-1 text-start"
                >
                  <span className="min-w-0 grow">
                    <span className="block text-lg font-semibold">
                      {t(`FreeLibraryStep${n}`)}
                      {done && <span className="sr-only"> ({t('FreeLibraryDone')})</span>}
                    </span>
                    <span className="text-foreground-muted block text-sm break-words">{summaries[n]}</span>
                  </span>
                  <span className="material-symbols text-2xl" aria-hidden="true">
                    {isOpen ? 'expand_less' : 'expand_more'}
                  </span>
                </button>
              </h2>
              {isOpen && (
                <div id={`${fieldId}-${n}`} className="border-border bg-primary/40 mt-2 flex flex-col gap-4 rounded-md border p-3 sm:p-4">
                  {content[n]}
                </div>
              )}
            </section>
          </li>
        )
      })}
    </ol>
  )

  const { ratings, community, own, stops_common, stops_own } = state.extras
  const listed = (...names: (string | false)[]) => {
    const text = names.filter(Boolean).join(', ') || t('FreeLibraryOff')
    return text[0].toLocaleUpperCase(locale) + text.slice(1)
  }
  const ratingSummary = listed(ratings && community && t('FreeLibraryRatingsCommunity'), ratings && own && t('FreeLibraryRatingsOwn'))
  const stopSummary = listed(stops_common && t('FreeLibraryListCommon'), stops_own && t('FreeLibraryListsOwn'))
  const settings = (
    <>
      {row(
        3,
        'library_music',
        t('FreeLibraryStep3'),
        t('FreeLibraryLibraryLine', { name: state.library.name, percent: state.library.percent }),
        <>
          <div className="flex max-w-xl flex-col gap-3">{libraryFields}</div>
          <Next label={t('ButtonSave')} problems={libraryProblems} busy={busy} onClick={() => goOn(3, () => send('library', library))} />
        </>
      )}
      {row(4, 'checklist', t('FreeLibraryStep4'), summaries[4], content[4])}
      {row(6, 'download', t('FreeLibraryStep6'), summaries[6], content[6])}
      {row(
        RATINGS,
        'star',
        t('FreeLibraryCardRatings'),
        ratingSummary,
        <>
          {ratingFields}
          <Next label={t('ButtonSave')} busy={busy} waits={running} onClick={() => saveExtras('ratings', 'community', 'own')} />
        </>
      )}
      {row(
        RECS,
        'recommend',
        t('FreeLibraryCardRecs'),
        t(state.extras.recs ? 'FreeLibraryRecsOn' : 'FreeLibraryRecsOff'),
        <>
          {recsField}
          <Next label={t('ButtonSave')} busy={busy} waits={running} onClick={() => saveExtras('recs')} />
        </>
      )}
      {row(
        VOICES,
        'mic',
        t('FreeLibraryCardVoices'),
        t(state.one_card ? 'FreeLibraryOneCard' : 'FreeLibraryCardForEach'),
        <>
          <SwitchRow label={t('FreeLibraryOneCard')} help={t('FreeLibraryOneCardHelp')} value={oneCard} onChange={setOneCard} />
          <Next label={t('ButtonSave')} busy={busy} onClick={() => goOn(VOICES, () => send('voices', { one_card: oneCard }))} />
        </>
      )}
      {row(
        SERIES,
        'account_tree',
        t('FreeLibraryCardSeries'),
        t(state.nested_series ? 'FreeLibraryNested' : 'FreeLibraryFlat'),
        <>
          <SwitchRow label={t('FreeLibraryNested')} help={t('FreeLibraryNestedHelp')} value={nestedSeries} onChange={setNestedSeries} />
          <Next label={t('ButtonSave')} busy={busy} onClick={() => goOn(SERIES, () => send('series', { nested_series: nestedSeries }))} />
        </>
      )}
      {row(
        STOP_LISTS,
        'visibility_off',
        t('FreeLibraryCardStops'),
        stopSummary,
        <>
          <p className="text-foreground-muted text-sm">{t('FreeLibraryStopListsHelp')}</p>
          {stopFields}
          <Next label={t('ButtonSave')} busy={busy} waits={running} onClick={() => saveExtras('stops_common', 'stops_own')} />
        </>
      )}
      {row(2, 'database', t('FreeLibraryStep2'), summaries[2], content[2])}
      {row(1, 'key', t('FreeLibraryStep1'), summaries[1], content[1])}
    </>
  )

  const moduleBlock = (
    <section
      ref={moduleRef}
      aria-labelledby={`${fieldId}-module`}
      className="border-border bg-primary/40 mb-5 flex flex-col gap-3 rounded-md border p-3 sm:p-4"
    >
      <h2 id={`${fieldId}-module`} className="flex items-center gap-2 text-lg font-semibold">
        <span className="material-symbols text-foreground-muted text-xl leading-none" aria-hidden="true">
          extension
        </span>
        {t('FreeLibraryModule')}
      </h2>
      <p>
        {t('FreeLibraryModuleVersion', { version: state.module.version })}
        {state.module.checked && <span className="text-foreground-muted"> {t('FreeLibraryChecked', { time: formatTime(state.module.checked) })}</span>}
      </p>
      {state.module.available && state.module.latest && (
        <Note icon="new_releases" tone="text-info">
          {t('FreeLibraryModuleNew', { version: state.module.latest })}
          {(locale.startsWith('ru') ? state.module.notes?.ru : state.module.notes?.en) && (
            <span className="text-foreground-muted block text-sm">{locale.startsWith('ru') ? state.module.notes?.ru : state.module.notes?.en}</span>
          )}
        </Note>
      )}
      {state.module.error && (
        <Note icon="error" tone="text-error">
          {errorText(`update_${state.module.error}`)}
        </Note>
      )}
      <SwitchRow
        label={t('FreeLibraryModuleAuto')}
        help={t('FreeLibraryModuleAutoHelp')}
        value={state.module.auto}
        onChange={(auto) => run(() => send('module', { auto }))}
      />
      <div className="flex flex-wrap gap-3">
        {state.module.available ? (
          <Btn color="bg-success" loading={state.module.asked} disabled={busy} onClick={() => run(() => send('module', { action: 'install' }))}>
            {t('FreeLibraryModuleUpdate')}
          </Btn>
        ) : (
          <Btn loading={state.module.asked} disabled={busy} onClick={() => run(() => send('module', { action: 'check' }))}>
            {t('FreeLibraryModuleCheck')}
          </Btn>
        )}
        {settled && (
          <Btn disabled={busy || running} onClick={askRemoveLibrary} className="text-error! gap-2 px-4">
            <span className="material-symbols text-xl" aria-hidden="true">
              delete
            </span>
            {t('FreeLibraryRemoveLibrary')}
          </Btn>
        )}
        <Btn disabled={busy || running} onClick={askLeave} className="text-error! gap-2 px-4">
          <span className="material-symbols text-xl" aria-hidden="true">
            extension_off
          </span>
          {t('FreeLibraryLeave')}
        </Btn>
      </div>
    </section>
  )

  return (
    <SettingsContent
      icon={<FreeLibraryIcon className="size-6" />}
      title={t('HeaderFreeLibrary')}
      description={t(settled ? 'FreeLibraryDescriptionReady' : 'FreeLibraryDescription')}
      className="max-w-6xl"
    >
      {settled ? (
        <>
          {status}
          {moduleBlock}
          {settings}
        </>
      ) : (
        <>
          {/* the status is below the steps: whoever has pressed the button of the last one looks there */}
          {steps}
          {status}
        </>
      )}

      <TransfersSection
        run={run}
        busy={busy}
        formatSize={formatSize}
        formatTime={formatTime}
        errorText={errorText}
        plain={settled}
        open={more}
        onToggle={() => setMore(!more)}
      >
        {!settled && moduleBlock}
      </TransfersSection>

      <AddonsSection
        errorText={errorText}
        ask={(message, action, label) =>
          setConfirm({
            isOpen: true,
            message,
            yesButtonText: label,
            yesButtonClassName: 'bg-error text-error-foreground',
            onConfirm: () => {
              setConfirm(null)
              action()
            }
          })
        }
      />

      {confirm && <ConfirmDialog {...confirm} onClose={() => setConfirm(null)} />}
      <Modal isOpen={choosingFolder} onClose={() => setChoosingFolder(false)}>
        {/* the chooser fills the window it is in, the same as in the settings of a library */}
        <p className="bg-bg text-warning rounded-t-lg px-4 py-3 text-sm font-semibold">{t('FreeLibraryFolderEmpty')}</p>
        <div className="relative h-[32rem] max-h-[calc(100dvh-8rem)] overflow-hidden rounded-b-lg">
          <LibraryFolderChooser
            paths={[]}
            onBack={() => setChoosingFolder(false)}
            onSelect={(path) => {
              setSource({ ...source, path })
              setChoosingFolder(false)
            }}
          />
        </div>
      </Modal>
    </SettingsContent>
  )
}

interface NextProps {
  onClick: () => void
  disabled?: boolean
  busy?: boolean
  label?: string
  /** What is missing or wrong. The button does not work until it is put right, and says why. */
  problems?: string[]
  /** The module is at work: the button will be back by itself. */
  waits?: boolean
}

function Next({ onClick, disabled, busy, label, problems = [], waits }: NextProps) {
  const t = useTypeSafeTranslations()
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <Btn color="bg-success" onClick={onClick} disabled={disabled || waits || problems.length > 0} loading={busy}>
        {label ?? t('FreeLibraryNext')}
      </Btn>
      <div className="flex min-w-0 flex-1 basis-64 flex-col gap-1">
        {problems.map((problem) => (
          <Note key={problem} icon="cancel" tone="text-error">
            {problem}
          </Note>
        ))}
        {waits && !problems.length && (
          <Note icon="hourglass_top" tone="text-foreground-muted">
            {t('FreeLibraryWaits')}
          </Note>
        )}
      </div>
    </div>
  )
}

/** What is chosen in total; the same rules as Catalog.wanted() in the module. */
function countChosen(catalog: FreeLibraryCatalog, choice: Choice) {
  const genres = new Set(choice.genres)
  const subs = new Set(choice.subs)
  const authorsOff = new Set(choice.authors_off)
  const booksOff = new Set(choice.books_off)
  const total = { books: 0, voices: 0, megabytes: 0 }
  for (const [id, , authors, links, langs] of catalog.books) {
    const spoken = Object.entries(langs).filter(([code]) => choice.langs.includes(code))
    if (!spoken.length || booksOff.has(id)) continue
    if (!links.some(([genre, sub]) => genres.has(genre) && subs.has(sub))) continue
    if (authors.length && authors.every((author) => authorsOff.has(author))) continue
    total.books++
    spoken.forEach(([, [voices, megabytes]]) => {
      total.voices += voices
      total.megabytes += megabytes
    })
  }
  return total
}
