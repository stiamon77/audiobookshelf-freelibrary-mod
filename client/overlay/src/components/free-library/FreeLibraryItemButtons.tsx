'use client'

import { deleteMediaProgressAction } from '@/app/actions/mediaActions'
import Btn from '@/components/ui/Btn'
import IconBtn from '@/components/ui/IconBtn'
import Tooltip from '@/components/ui/Tooltip'
import ConfirmDialog, { type ConfirmState } from '@/components/widgets/ConfirmDialog'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useUser } from '@/contexts/UserContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useRouter } from 'next/navigation'
import { useRef, useState } from 'react'
import { useFreeLibrary } from './activity'
import { getItem, type ItemInfo, type StopKind, textCommand } from './api'
import { type StopPick, StopPopover, useStopChoices } from './FreeLibraryStopForm'
import { useItemInfo } from './itemInfo'
import { useBookCommands } from './useBookCommands'

interface FreeLibraryItemButtonsProps {
  itemId: string
  libraryId: string
  title: string
}

/** In the row of buttons on the page of a book: the stop list and the deleting of the files; downloading is in FreeLibraryMainButtons. Shows nothing for books of other libraries. */
export default function FreeLibraryItemButtons({ itemId, libraryId, title }: FreeLibraryItemButtonsProps) {
  const t = useTypeSafeTranslations()
  const router = useRouter()
  const { showToast } = useGlobalToast()
  const { info, run } = useItemInfo(itemId)
  const library = useFreeLibrary(libraryId)
  const [busy, setBusy] = useState(false)
  const [confirmState, setConfirmState] = useState<ConfirmState | null>(null)
  const { remove, hide, question } = useBookCommands(libraryId)
  const { userMediaProgress } = useUser()
  const stopChoices = useStopChoices()
  const [asking, setAsking] = useState(false)
  const stopButton = useRef<HTMLButtonElement>(null)

  const act = async (command: (lang: string) => Promise<ItemInfo | null>) => {
    setBusy(true)
    try {
      await run(command)
    } catch {
      showToast(t('FreeLibraryError_internal'), { type: 'error' })
    } finally {
      setBusy(false)
    }
  }

  /** Commands for the files say themselves how it went; then ask what is there now. */
  const files = (command: (items: string[]) => Promise<boolean>) =>
    act(async (lang) => {
      await command([itemId])
      return getItem(itemId, lang)
    })

  const askRemove = () =>
    setConfirmState({
      ...question(1, info?.size ?? 0, title),
      onConfirm: () => {
        setConfirmState(null)
        void files(remove)
      }
    })

  const progress = userMediaProgress.getForLibraryItem(itemId)
  const begun = !!progress && (progress.isFinished || progress.progress > 0 || progress.ebookProgress > 0)
  const askReset = () =>
    setConfirmState({
      isOpen: true,
      message: t('MessageConfirmResetProgress'),
      yesButtonText: t('ButtonReset'),
      yesButtonClassName: 'bg-error text-error-foreground',
      onConfirm: () => {
        setConfirmState(null)
        if (progress) deleteMediaProgressAction(progress.id).catch(() => showToast(t('ToastFailedToUpdate'), { type: 'error' }))
      }
    })

  if (!info) return null

  const names = (wanted: StopKind) =>
    info.hide
      .filter(({ kind }) => kind === wanted)
      .map(({ name }) => name)
      .join(', ') || null
  const genres = info.hide.filter(({ kind }) => kind === 'genre').map(({ id, name }): [number, string] => [id, name])
  const choices = library
    ? stopChoices({ own: library.stops, forAll: library.stops_common, count: 1, author: names('author'), narrator: names('narrator'), genres })
    : []
  const applyStops = async (pick: StopPick) => {
    setBusy(true)
    const done = await hide([itemId], pick)
    setBusy(false)
    if (done && pick.mine.length) router.push(`/library/${libraryId}`)
    return done
  }

  const look = 'mx-0.5 h-11 items-center gap-2 px-3 md:h-9'

  return (
    <>
      {choices.length > 0 && (
        <Tooltip text={t('FreeLibraryAddToStopList')} position="top">
          <span className="inline-flex">
            <IconBtn
              ref={stopButton}
              size="small"
              outlined
              ariaLabel={t('FreeLibraryAddToStopList')}
              aria-haspopup="dialog"
              aria-expanded={asking}
              disabled={busy}
              onClick={() => setAsking(!asking)}
              className="mx-0.5"
            >
              visibility_off
            </IconBtn>
          </span>
        </Tooltip>
      )}
      {asking && <StopPopover choices={choices} busy={busy} anchor={stopButton} onApply={applyStops} onClose={() => setAsking(false)} />}
      {begun && (
        <Tooltip text={t('ButtonResetProgress')} position="top">
          <span className="inline-flex">
            <IconBtn size="small" outlined ariaLabel={t('ButtonResetProgress')} onClick={askReset} className="mx-0.5">
              restart_alt
            </IconBtn>
          </span>
        </Tooltip>
      )}
      {info.state === 'audio' && info.can_remove && (
        <Btn size="small" disabled={busy} onClick={askRemove} className={`text-error! ${look}`}>
          <span className="material-symbols text-xl" aria-hidden="true">
            delete
          </span>
          {t('FreeLibraryRemoveFiles')}
        </Btn>
      )}
      {info.state !== 'audio' && info.text?.state === 'here' && info.text.can_remove && (
        <Btn size="small" disabled={busy} onClick={() => act((lang) => textCommand(itemId, 'remove', lang))} className={`text-error! ${look}`}>
          <span className="material-symbols text-xl" aria-hidden="true">
            delete
          </span>
          {t('FreeLibraryRemoveText')}
        </Btn>
      )}
      {info.state === 'stub' && info.error && (
        <p role="status" className="text-warning ms-2 min-w-0 flex-1 basis-56 text-sm">
          {t(info.error === 'low_space' ? 'FreeLibraryItemNoRoom' : 'FreeLibraryItemFailed')}
        </p>
      )}
      {confirmState && (
        <ConfirmDialog
          {...confirmState}
          title={confirmState.yesButtonText === t('ButtonReset') ? t('ButtonResetProgress') : t('FreeLibraryRemoveTitle')}
          onClose={() => setConfirmState(null)}
        />
      )}
    </>
  )
}
