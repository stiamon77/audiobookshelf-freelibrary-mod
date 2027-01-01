'use client'

import Btn from '@/components/ui/Btn'
import Dropdown from '@/components/ui/Dropdown'
import IconBtn from '@/components/ui/IconBtn'
import Modal from '@/components/modals/Modal'
import TextInput from '@/components/ui/TextInput'
import ToggleSwitch from '@/components/ui/ToggleSwitch'
import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { copyToClipboard } from '@/lib/clipboard'
import { Fragment, useCallback, useEffect, useId, useState } from 'react'
import { type AddonBlock, type AddonButton, type AddonRow, type AddonView, FreeLibraryError, getAddons, sendAddon } from './freeLibraryApi'
import FoldButton from './FoldButton'
import LibraryFolderChooser from '../libraries/LibraryFolderChooser'

const TONES = { ok: 'text-success', warn: 'text-warning', error: 'text-error', info: 'text-info' } as const
const ICONS = { ok: 'check_circle', warn: 'warning', error: 'error', info: 'info' } as const
type Values = Record<string, string | number | boolean>

type Order = { key: string; down: boolean }

/** Rows without a value go last, whichever way the list is sorted. */
function sorted(rows: AddonRow[], { key, down }: Order) {
  return [...rows].sort((a, b) => {
    const [x, y] = [a.sort?.[key] ?? null, b.sort?.[key] ?? null]
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    const d = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })
    return (down ? -d : d) || a.title.localeCompare(b.title)
  })
}

interface AddonsSectionProps {
  /** Asks before something that cannot be taken back */
  ask: (text: string, action: () => void, label: string) => void
  errorText: (code: string) => string
}

/** Pages of the add-ons, drawn from what they describe. Nothing is shown when there are none. */
export default function AddonsSection({ ask, errorText }: AddonsSectionProps) {
  const t = useTypeSafeTranslations()
  const baseId = useId()
  const [addons, setAddons] = useState<AddonView[]>([])
  const [open, setOpen] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  // what is being typed; the page is asked again every few seconds and must not wipe it
  const [typed, setTyped] = useState<Record<string, Values>>({})
  const [choosing, setChoosing] = useState<{ label: string; take: (path: string) => void } | null>(null)
  const [orders, setOrders] = useState<Record<string, Order>>({})
  const [copied, setCopied] = useState<{ row: string; done: boolean } | null>(null)

  const refresh = useCallback(() => {
    getAddons()
      .then(setAddons)
      .catch(() => {}) // the page above already says that the module is not answering
  }, [])

  useEffect(() => {
    const first = setTimeout(refresh, 0)
    const timer = setInterval(refresh, 3000)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [refresh])

  const run = async (addon: string, button: AddonButton, data: object = {}, form?: string) => {
    setBusy(`${addon}-${button.do}-${JSON.stringify((data as { id?: string }).id ?? '')}`)
    setFailure(null)
    try {
      setAddons(await sendAddon(addon, button.do, data))
      if (form) setTyped(({ [form]: _, ...rest }) => rest)
    } catch (error) {
      const text = error instanceof FreeLibraryError && error.params?.text
      setFailure(text ? String(text) : errorText(error instanceof FreeLibraryError ? error.code : 'internal'))
    } finally {
      setBusy(null)
    }
  }

  const copy = async (row: string, text: string) => {
    const done = await copyToClipboard(text).then(
      () => true,
      () => false
    )
    setCopied({ row, done })
    setTimeout(() => setCopied((now) => (now?.row === row ? null : now)), 2500)
  }

  const buttons = (addon: string, list: AddonButton[], data: object = {}, form?: string) =>
    list.map((button) => (
      <Btn
        key={button.do}
        size="small"
        color={button.main ? 'bg-success' : undefined}
        disabled={!!busy || button.disabled}
        loading={busy === `${addon}-${button.do}-${JSON.stringify((data as { id?: string }).id ?? '')}`}
        className={`min-h-11 gap-2 px-4 ${button.danger ? 'text-error!' : ''}`}
        onClick={() => {
          const go = () => run(addon, button, data, form)
          if (button.ask) ask(button.ask, go, button.label)
          else go()
        }}
      >
        {button.icon && (
          <span className="material-symbols text-xl leading-none" aria-hidden="true">
            {button.icon}
          </span>
        )}
        {button.label}
      </Btn>
    ))

  const block = (addon: string, x: AddonBlock) => {
    if (x.kind === 'note')
      return (
        <p className={`flex items-start gap-2 ${TONES[x.tone]}`} role={x.tone === 'error' ? 'alert' : undefined}>
          <span className="material-symbols text-xl leading-6" aria-hidden="true">
            {ICONS[x.tone]}
          </span>
          <span className="min-w-0 break-words">{x.text}</span>
        </p>
      )
    if (x.kind === 'text') return <p className="text-foreground-muted text-sm break-words whitespace-pre-line">{x.text}</p>
    if (x.kind === 'progress')
      return (
        <div role="status">
          <p className="mb-1 text-sm">{x.text}</p>
          <div className="bg-primary h-2 overflow-hidden rounded-full">
            <div className="bg-success h-full" style={{ width: `${x.total ? Math.min(100, (100 * x.done) / x.total) : 0}%` }} />
          </div>
        </div>
      )
    if (x.kind === 'buttons') return <div className="flex flex-wrap gap-3">{buttons(addon, x.buttons)}</div>
    if (x.kind === 'form') {
      const id = `${addon}-${x.id}`
      const values: Values = { ...Object.fromEntries(x.fields.map((f) => [f.key, f.value])), ...typed[id] }
      const set = (key: string, value: string | number | boolean) => setTyped({ ...typed, [id]: { ...typed[id], [key]: value } })
      return (
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            const first = x.buttons.find((b) => b.main) ?? x.buttons[0]
            if (first && !busy) run(addon, first, values, id)
          }}
        >
          <div className="flex flex-wrap items-start gap-3">
            {x.fields.map((f) =>
              f.type === 'switch' ? (
                <div key={f.key} className="w-full">
                  <ToggleSwitch label={f.label} value={!!values[f.key]} onChange={(value) => set(f.key, value)} />
                  {f.help && <p className="text-foreground-muted ps-11 text-sm">{f.help}</p>}
                </div>
              ) : (
                <div key={f.key} className={f.wide ? 'w-full' : f.type === 'number' ? 'w-28' : 'w-full sm:w-64'}>
                  <div className="flex flex-wrap items-end gap-3">
                    <div className="min-w-0 grow basis-60">
                      <TextInput
                        label={f.label}
                        type={f.type === 'folder' ? 'text' : f.type}
                        autocomplete={f.type === 'password' ? 'new-password' : 'off'}
                        placeholder={f.placeholder}
                        value={values[f.key] as string | number}
                        onChange={(value) => set(f.key, f.type === 'number' ? Number(value) : value)}
                      />
                    </div>
                    {f.type === 'folder' && (
                      <Btn
                        onClick={() => setChoosing({ label: f.label, take: (path) => set(f.key, path) })}
                        ariaLabel={`${t('FreeLibraryPickFolder')}: ${f.label}`}
                        className="gap-2 px-4"
                      >
                        <span className="material-symbols text-xl" aria-hidden="true">
                          folder_open
                        </span>
                        {t('FreeLibraryPickFolder')}
                      </Btn>
                    )}
                  </div>
                  {f.help && <p className="text-foreground-muted mt-1 text-sm">{f.help}</p>}
                </div>
              )
            )}
          </div>
          <div className="flex flex-wrap gap-3">{buttons(addon, x.buttons, values, id)}</div>
        </form>
      )
    }
    const list = `${addon}-${x.id}`
    const order = orders[list] ?? (x.sort?.[0] && { key: x.sort[0].key, down: !!x.sort[0].down })
    const setOrder = (next: Order) => setOrders({ ...orders, [list]: next })
    const turn = order && t(order.down ? 'FreeLibraryAddonSortUp' : 'FreeLibraryAddonSortDown')
    return (
      <div>
        {x.title && <h3 className="mb-2 font-semibold">{x.title}</h3>}
        {x.rows.length === 0 && <p className="text-foreground-muted text-sm">{x.empty}</p>}
        {x.sort && order && x.rows.length > 1 && (
          <div className="mb-3 flex items-end gap-2">
            <Dropdown
              label={t('FreeLibraryAddonSort')}
              value={order.key}
              items={x.sort.map((s) => ({ text: s.label, value: s.key }))}
              size="large"
              className="w-full sm:w-56"
              onChange={(key) => setOrder({ key: String(key), down: !!x.sort?.find((s) => s.key === key)?.down })}
            />
            <Tooltip text={turn} position="top">
              <IconBtn ariaLabel={turn} className="size-11" size="custom" onClick={() => setOrder({ ...order, down: !order.down })}>
                {order.down ? 'arrow_downward' : 'arrow_upward'}
              </IconBtn>
            </Tooltip>
          </div>
        )}
        <ul className="divide-border border-border max-h-[32rem] divide-y overflow-y-auto rounded-md border empty:hidden">
          {(order ? sorted(x.rows, order) : x.rows).map((r) => (
            <li key={r.id} className={`flex items-center gap-3 px-3 py-2 ${r.buttons?.length ? 'flex-wrap' : ''}`}>
              <span className={`material-symbols text-xl leading-none ${r.tone ? TONES[r.tone] : 'text-foreground-muted'}`} aria-hidden="true">
                {r.icon ?? (r.tone ? ICONS[r.tone] : 'book_2')}
              </span>
              <span className={`min-w-0 grow ${r.buttons?.length ? 'basis-56' : ''}`}>
                <span className="block break-words">{r.title}</span>
                {r.text && <span className="text-foreground-muted block text-sm break-words">{r.text}</span>}
                {r.facts && (
                  <span className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                    {r.facts.map((f) => (
                      <span key={f.label} className={f.tone ? TONES[f.tone] : undefined}>
                        <span className="text-foreground-muted">{f.label}</span> {f.text}
                      </span>
                    ))}
                  </span>
                )}
              </span>
              {r.copy && (
                <Tooltip
                  text={copied?.row === r.id ? t(copied.done ? 'FreeLibraryAddonCopied' : 'FreeLibraryAddonNotCopied') : r.copy.label}
                  position="left"
                  lazy
                >
                  <IconBtn ariaLabel={r.copy.label} className="size-11" size="custom" onClick={() => copy(r.id, r.copy?.text ?? '')}>
                    {copied?.row !== r.id ? 'content_copy' : copied.done ? 'check' : 'error'}
                  </IconBtn>
                </Tooltip>
              )}
              {r.buttons && <span className="flex flex-wrap gap-2">{buttons(addon, r.buttons, { id: r.id })}</span>}
            </li>
          ))}
        </ul>
        <p className="sr-only" role="status">
          {copied && t(copied.done ? 'FreeLibraryAddonCopied' : 'FreeLibraryAddonNotCopied')}
        </p>
      </div>
    )
  }

  const sections = addons.map((addon) => (
    <section key={addon.id} aria-label={addon.title} className="border-border mt-5 rounded-md border p-3 sm:p-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <span className="material-symbols text-foreground-muted text-xl leading-none" aria-hidden="true">
          {addon.icon}
        </span>
        {addon.title}
      </h2>
      <p className="text-foreground-muted mb-2 text-sm">{t('FreeLibraryAddonHelp')}</p>
      {addon.error && <div className="my-2">{block(addon.id, { kind: 'note', tone: 'error', text: addon.error })}</div>}
      {addon.sections?.map((s) => {
        const id = `${addon.id}-${s.id}`
        return (
          <div key={s.id} className="border-border border-t py-2">
            <FoldButton
              icon={s.icon}
              title={s.title}
              summary={s.summary}
              open={open === id}
              controls={`${baseId}-${id}`}
              onClick={() => {
                setOpen(open === id ? null : id)
                setFailure(null)
              }}
            />
            {open === id && (
              <div id={`${baseId}-${id}`} className="border-border bg-primary/40 my-2 flex flex-col gap-4 rounded-md border p-3 sm:p-4">
                {failure && block(addon.id, { kind: 'note', tone: 'error', text: failure })}
                {s.blocks.map((x, n) => (
                  <Fragment key={'id' in x ? x.id : `${x.kind}-${n}`}>{block(addon.id, x)}</Fragment>
                ))}
              </div>
            )}
          </div>
        )
      })}
    </section>
  ))
  return (
    <>
      {sections}
      <Modal isOpen={!!choosing} onClose={() => setChoosing(null)}>
        {/* the chooser fills the window it is in, the same as in the settings of a library */}
        <p className="bg-bg rounded-t-lg px-4 py-3 text-sm font-semibold">{choosing?.label}</p>
        <div className="relative h-[32rem] max-h-[calc(100dvh-8rem)] overflow-hidden rounded-b-lg">
          <LibraryFolderChooser
            paths={[]}
            onBack={() => setChoosing(null)}
            onSelect={(path) => {
              choosing?.take(path)
              setChoosing(null)
            }}
          />
        </div>
      </Modal>
    </>
  )
}
