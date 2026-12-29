/** One star, filled from the left as far as the rating goes. fill: 0-1 */
export default function StarIcon({ fill }: { fill: number }) {
  return (
    <span dir="ltr" aria-hidden="true" className="relative inline-block shrink-0 leading-none">
      <span className="material-symbols fill text-foreground/20 block">star</span>
      {/* the glyph has empty edges of about a tenth, so the visible part is stretched over the rest */}
      <span className="absolute inset-y-0 left-0 overflow-hidden" style={{ width: `${fill <= 0 ? 0 : fill >= 1 ? 100 : 10 + fill * 80}%` }}>
        <span className="material-symbols fill block text-yellow-400">star</span>
      </span>
    </span>
  )
}
