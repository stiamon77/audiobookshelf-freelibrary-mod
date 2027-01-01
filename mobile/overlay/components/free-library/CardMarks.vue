<template>
  <div v-if="shown" class="pointer-events-none" :class="inline ? 'flex items-center' : 'absolute inset-0 z-10'" :style="{ fontSize: `${font}px`, gap: '0.5em' }">
    <!-- the upper left corner: series inside of a series -->
    <div v-if="subseries" class="flex" :class="inline ? '' : 'absolute left-0 top-0'" :style="{ padding: inline ? 0 : '0.4em', fontSize: inline ? null : `${pillFont}px` }">
      <span role="img" :aria-label="$getString('FreeLibrarySubseries', [subseries])" :class="pill">
        <span class="material-symbols" style="font-size: 1.15em; line-height: 1" aria-hidden="true">account_tree</span><span class="pl-0.5">{{ subseries }}</span>
      </span>
    </div>

    <!-- the same corner on the shelves picked for the listener: what is new, or what the book is like -->
    <div v-else-if="why && !inline" class="absolute left-0 top-0 max-w-full" style="padding: 0.4em">
      <p class="truncate rounded-full font-semibold leading-none" :class="note.fresh ? 'bg-yellow-400 text-black' : 'bg-black/80 text-yellow-400'" style="padding: 0.35em 0.7em" :style="{ fontSize: `${Math.max(10.5, 0.8 * pillFont)}px` }">{{ why }}</p>
    </div>

    <!-- below: can it be listened to and read, and under it what is being downloaded, or the ratings in a line -->
    <div :class="inline ? 'flex items-center' : 'absolute inset-x-0 bottom-0'" :style="inline ? { gap: '0.5em' } : { padding: '0 0.35em 0.55em' }">
      <div v-if="sound || (card && card.text)" class="flex" :style="{ gap: inline ? '0.5em' : '0.25em', fontSize: inline ? null : `${pillFont}px`, paddingBottom: inline ? 0 : '0.25em' }">
        <free-library-media-mark v-if="sound" kind="sound" :state="sound" :count="card.voices" :plain="inline" :style="inline ? null : { height: '1.6em', minWidth: '1.6em' }" />
        <free-library-media-mark v-if="card.text" kind="text" :state="card.text" :plain="inline" :style="inline ? null : { height: '1.6em', minWidth: '1.6em' }" />
      </div>
      <div v-if="percent !== null && !inline" class="bg-black/70 text-white text-center" style="border-radius: 0.8em; padding: 0.25em 0.7em 0.45em">
        <p class="truncate leading-tight">{{ percent < 0 ? $strings.FreeLibraryCardQueued : $getString('FreeLibraryCardLoading', [percent]) }}</p>
        <div class="rounded-full bg-white/30 overflow-hidden" style="height: 0.3em; margin-top: 0.25em"><div class="h-full bg-success" :style="{ width: Math.max(0, percent) + '%' }" /></div>
      </div>
      <div v-else-if="marks.length" class="flex" :class="inline ? '' : 'justify-between'" :style="{ gap: inline ? '0.5em' : '0.2em' }">
        <span v-for="mark in marks" :key="mark.kind" role="img" :aria-label="`${mark.name}: ${$getString('FreeLibraryOfTen', [$freeLibrary.number(mark.value)])}`" :class="pill" class="whitespace-nowrap tabular-nums" style="gap: 0.1em">
          <span class="material-symbols fill opacity-70" :style="{ fontSize: mark.kind === 'community' ? '1.5em' : '1.25em', lineHeight: 1 }" aria-hidden="true">{{ mark.icon }}</span>
          <span v-if="stars" class="relative block" style="font-size: 0.9em; line-height: 1; margin-inline-start: -0.07em" dir="ltr" aria-hidden="true">
            <span class="material-symbols fill block opacity-30" style="font-size: inherit; line-height: 1">star</span>
            <span class="absolute inset-y-0 left-0 overflow-hidden text-yellow-400" :style="{ width: `${10 + mark.value * 8}%` }"><span class="material-symbols fill block" style="font-size: inherit; line-height: 1">star</span></span>
          </span>
          {{ $freeLibrary.number(mark.value) }}
        </span>
      </div>
    </div>
  </div>
</template>

<script>
/** On the cover of a book or a series: can it be listened to and read, how many recordings there are, and the ratings, as in the browser. */
export default {
  props: {
    items: { type: Array, default: () => [] }, // one book, or the books of a series
    libraryId: { type: String, default: null },
    series: Boolean,
    /** Why the module has put the book on this shelf */
    note: { type: Object, default: null },
    subseries: { type: Number, default: 0 },
    size: { type: Number, default: 1 },
    /** The room for this, in pixels */
    width: { type: Number, default: 160 },
    inline: Boolean
  },
  watch: {
    items: {
      immediate: true,
      handler(items, before) {
        if (String(items) !== String(before)) this.$freeLibrary.want(items)
      }
    }
  },
  computed: {
    state() {
      return this.$freeLibrary.state
    },
    shown() {
      return this.$freeLibrary.isOurs(this.libraryId) && (this.card || this.marks.length || this.subseries || this.why || this.percent !== null)
    },
    why() {
      if (!this.note) return ''
      if (this.note.fresh) return this.$strings[`FreeLibraryFresh_${this.note.fresh}`] || ''
      if (this.note.why === 'top') return this.$strings.FreeLibraryLike_top
      const kind = ['author', 'genre'].includes(this.note.why) ? `FreeLibraryLike_${this.note.why}` : 'FreeLibraryLike'
      return this.note.like ? this.$getString(kind, [this.note.like]) : ''
    },
    card() {
      return this.series ? null : this.state.cards[this.items[0]] || null
    },
    /** 'here', 'away' or null; modules before 0.12 only tell whether the files are there */
    sound() {
      if (!this.card) return null
      return this.card.sound !== undefined ? this.card.sound : { true: 'here', false: 'away' }[this.card.audio] || null
    },
    percent() {
      return this.series ? null : this.state.loading[this.items[0]] ?? null
    },
    /** The community; the book and the recording as rated on this server. Only what is there. */
    marks() {
      return [
        { kind: 'community', icon: 'groups', name: this.$strings.FreeLibraryCommunityShort },
        { kind: 'book', icon: 'person', name: this.$strings.FreeLibraryServerBook },
        { kind: 'voice', icon: 'mic', name: this.$strings.FreeLibraryServerVoice }
      ]
        .map((mark, place) => ({ ...mark, value: this.average(place) }))
        .filter((mark) => mark.value)
    },
    pillFont() {
      return 16 * Math.max(0.7, 0.85 * this.size)
    },
    /** How many letters wide the line is, with the small stars and without them */
    line() {
      const [before, more] = this.inline ? [6, 0.5] : [0.7, 0.8]
      return { full: before + (4.1 + more) * this.marks.length, short: before + (3 + more) * this.marks.length }
    },
    /** Where the cover is too narrow, the icons and the numbers stay */
    stars() {
      return this.width / this.line.full >= 10
    },
    font() {
      const most = this.inline ? 12.8 : 0.9 * this.pillFont
      return Math.max(9, Math.min(most, this.width / (this.stars ? this.line.full : this.line.short)))
    },
    pill() {
      return this.inline ? 'inline-flex items-center' : 'inline-flex items-center rounded-full bg-black/70 text-white leading-none h-[1.6em] px-[0.35em]'
    }
  },
  methods: {
    average(place) {
      const books = {} // a book with several recordings counts once
      this.items.forEach((id) => {
        const card = this.state.cards[id]
        if (card?.rating[place]) books[place === 2 ? id : card.book] = card.rating[place]
      })
      const values = Object.values(books)
      return values.length ? Math.round((10 * values.reduce((sum, value) => sum + value, 0)) / values.length + 1e-6) / 10 : null
    }
  },
  created() {
    this.$freeLibrary.watch()
  },
  beforeDestroy() {
    this.$freeLibrary.unwatch()
  }
}
</script>
