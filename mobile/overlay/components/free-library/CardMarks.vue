<template>
  <div v-if="shown" class="pointer-events-none" :class="inline ? 'flex items-center' : 'absolute inset-0 z-10'" :style="{ fontSize: `${font}px`, gap: '0.5em' }">
    <!-- the upper left corner: is it on the server; the right one belongs to Audiobookshelf -->
    <div class="flex" :class="inline ? '' : 'absolute left-0 top-0'" :style="{ gap: inline ? '0.5em' : '0.25em', padding: inline ? 0 : '0.4em', fontSize: inline ? null : `${pillFont}px` }">
      <span v-if="card && card.audio !== null" role="img" :aria-label="card.audio ? $strings.FreeLibraryCardAudio : $strings.FreeLibraryCardStub" :class="[pill, card.audio ? 'text-green-400' : '']">
        <span class="material-symbols" :class="card.audio ? 'fill' : ''" style="font-size: 1.15em; line-height: 1" aria-hidden="true">{{ card.audio ? 'cloud_done' : 'cloud_off' }}</span>
      </span>
      <span v-if="inline && voices" role="img" :aria-label="$getString('FreeLibraryVoicesCount', [card.voices])" :class="pill">
        <span class="material-symbols fill" style="font-size: 1.1em; line-height: 1" aria-hidden="true">mic</span>{{ card.voices }}
      </span>
      <span v-if="subseries" role="img" :aria-label="$getString('FreeLibrarySubseries', [subseries])" :class="pill">
        <span class="material-symbols" style="font-size: 1.15em; line-height: 1" aria-hidden="true">account_tree</span><span class="pl-0.5">{{ subseries }}</span>
      </span>
    </div>

    <!-- below: how many recordings, and under it what is being downloaded, or the ratings in a line -->
    <div :class="inline ? '' : 'absolute inset-x-0 bottom-0'" :style="inline ? null : { padding: '0 0.35em 0.55em' }">
      <div v-if="!inline && voices" class="flex" :style="{ fontSize: `${pillFont}px`, paddingBottom: '0.25em' }">
        <span role="img" :aria-label="$getString('FreeLibraryVoicesCount', [card.voices])" :class="pill">
          <span class="material-symbols fill" style="font-size: 1.1em; line-height: 1" aria-hidden="true">mic</span>{{ card.voices }}
        </span>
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
/** On the cover of a book or a series: are the files on the server, how many recordings there are, and the ratings, as in the browser. */
export default {
  props: {
    items: { type: Array, default: () => [] }, // one book, or the books of a series
    libraryId: { type: String, default: null },
    series: Boolean,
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
      return this.$freeLibrary.isOurs(this.libraryId) && (this.card || this.marks.length || this.subseries || this.percent !== null)
    },
    card() {
      return this.series ? null : this.state.cards[this.items[0]] || null
    },
    voices() {
      return this.card && this.card.voices > 1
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
