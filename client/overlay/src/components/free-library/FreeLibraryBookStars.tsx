'use client'

import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useLocale } from 'next-intl'
import { type ReactNode, useState } from 'react'
import { type Mark, rate } from './api'
import { useItemInfo } from './itemInfo'
import { forgetAuthors } from './FreeLibraryAuthorRating'
import StarIcon from './StarIcon'
import Stars from './Stars'
import { refreshVoices } from './voices'

const SIZE = 'text-4xl md:text-2xl'

function useNumber() {
  const locale = useLocale()
  return (value: number) => new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)
}

function Row({ icon, label, value, children }: { icon: string; label: string; value: number; children: ReactNode }) {
  const number = useNumber()
  return (
    <div>
      <p className="text-foreground-muted text-sm">{label}</p>
      <div className="flex items-center gap-2">
        <span aria-hidden="true" className="material-symbols fill text-foreground-muted block text-2xl leading-none md:text-xl">
          {icon}
        </span>
        {children}
        <span aria-hidden="true" className={mergeClasses('tabular-nums', value ? 'font-semibold' : 'text-foreground-muted')}>
          {value ? number(value) : '–'}
        </span>
      </div>
    </div>
  )
}

interface MyStarsProps {
  itemId: string
  kind: 'book' | 'voice'
  mark: Mark
  /** Next to the name: how the others on this server rated. */
  withAverage?: boolean
  size?: string
}

/** "My rating of the book" or "of the recording": the same in both places of the page, a press in one changes the other. */
export function MyStars({ itemId, kind, mark, withAverage = false, size = SIZE }: MyStarsProps) {
  const t = useTypeSafeTranslations()
  const number = useNumber()
  const { showToast } = useGlobalToast()
  const { run } = useItemInfo(itemId)
  const [preview, setPreview] = useState<number | null>(null)
  const name = t(kind === 'book' ? 'FreeLibraryMyBook' : 'FreeLibraryMyVoice')
  const label = withAverage && mark.average ? `${name} · ${t('FreeLibraryAverage', { rating: number(mark.average), votes: mark.votes })}` : name
  return (
    <Row icon={kind === 'book' ? 'person' : 'mic'} label={label} value={preview ?? mark.mine}>
      <Stars
        label={name}
        value={mark.mine}
        onRate={(value) =>
          run((lang) => rate(itemId, kind, value, lang))
            .then(() => {
              refreshVoices()
              forgetAuthors()
            })
            .catch(() => showToast(t('FreeLibraryError_internal'), { type: 'error' }))
        }
        onPreview={setPreview}
        className={size}
      />
    </Row>
  )
}

/** Under the cover: what the community thinks of the book, what I think of it and of the narrator. */
export default function FreeLibraryBookStars({ itemId }: { itemId: string }) {
  const t = useTypeSafeTranslations()
  const { info } = useItemInfo(itemId)
  if (!info?.community && !info?.book) return null
  const { community, book, voice } = info

  return (
    <div className="mx-auto flex w-max max-w-full flex-col gap-2 md:mx-0">
      {community && (
        <Row icon="groups" label={t('FreeLibraryCommunityShort')} value={community.rating}>
          <span className={mergeClasses('flex', SIZE)}>
            {[0, 2, 4, 6, 8].map((below) => (
              <StarIcon key={below} fill={Math.min(1, Math.max(0, (community.rating - below) / 2))} />
            ))}
          </span>
        </Row>
      )}
      {book && <MyStars itemId={itemId} kind="book" mark={book} />}
      {voice && <MyStars itemId={itemId} kind="voice" mark={voice} />}
    </div>
  )
}
