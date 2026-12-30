import Link from 'next/link'
import { Fragment, type ReactNode } from 'react'

interface SeriesPathProps {
  libraryId: string
  steps: { id?: string; name: string }[]
  /** what stands at the end, without a link */
  children?: ReactNode
  className?: string
}

/** From the outermost series inwards, every step is a link. */
export default function SeriesPath({ libraryId, steps, children, className }: SeriesPathProps) {
  return (
    <span className={`flex flex-wrap items-center gap-x-1 ${className ?? ''}`}>
      {steps.map(({ id, name }, i) => (
        <Fragment key={id ?? name}>
          {id ? (
            <Link href={`/library/${libraryId}/series/${id}`} className="link-underline">
              {name}
            </Link>
          ) : (
            <span>{name}</span>
          )}
          {(i < steps.length - 1 || children) && (
            <span className="material-symbols text-foreground-subdued text-base rtl:rotate-180" aria-hidden="true">
              chevron_right
            </span>
          )}
        </Fragment>
      ))}
      {children}
    </span>
  )
}
