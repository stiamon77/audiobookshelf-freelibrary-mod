import StarIcon from './StarIcon'

const SIZE = { groups: '1.35em', person: '1.1em', mic: '1.1em' } as const

/** Whose rating it is (the community, the listeners of this server, the narrator) and a star filled as far as the rating goes. fill: 0-1 */
export default function RatingIcon({ icon, fill }: { icon: keyof typeof SIZE; fill: number }) {
  return (
    <span dir="ltr" aria-hidden="true" className="inline-flex shrink-0 items-center leading-none">
      <span className="material-symbols fill block leading-none opacity-65 @max-[11em]:me-[0.1em]" style={{ fontSize: SIZE[icon] }}>
        {icon}
      </span>
      {/* under a narrow cover there is no room for three stars: the icons and the numbers stay */}
      <span className="flex items-center text-[1.3em] leading-none @max-[11em]:hidden">
        <StarIcon fill={fill} />
      </span>
    </span>
  )
}
