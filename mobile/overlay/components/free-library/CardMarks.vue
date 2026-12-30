<template>
  <div v-if="shown" class="pointer-events-none" :class="inline ? 'flex items-center' : 'absolute inset-x-0 bottom-0 z-20'" :style="{ fontSize: `${inline ? 0.8 : Math.max(0.7, 0.85 * size)}rem` }">
    <div v-if="percent !== null && !inline" class="bg-black/80 text-white text-center" style="padding: 0.3em 0.5em 0.6em">
      <p class="truncate leading-tight">{{ percent < 0 ? $strings.FreeLibraryCardQueued : $getString('FreeLibraryCardLoading', [percent]) }}</p>
      <div class="rounded-full bg-white/30 overflow-hidden" style="height: 0.3em; margin-top: 0.25em"><div class="h-full bg-success" :style="{ width: Math.max(0, percent) + '%' }" /></div>
    </div>
    <div v-else class="flex items-end justify-between" :class="inline ? '' : 'flex-wrap-reverse'" :style="inline ? { gap: '0.5em' } : { gap: '0.25em', padding: '0.4em 0.35em 0.55em' }">
      <div class="flex" style="gap: 0.25em">
        <span v-if="card && card.audio !== null" role="img" :aria-label="card.audio ? $strings.FreeLibraryCardAudio : $strings.FreeLibraryCardStub" :class="[pill, card.audio ? 'text-green-400' : '']">
          <span class="material-symbols" :class="card.audio ? 'fill' : ''" style="font-size: 1.15em; line-height: 1" aria-hidden="true">{{ card.audio ? 'cloud_done' : 'cloud_off' }}</span>
        </span>
        <span v-if="card && card.voices > 1" role="img" :aria-label="$getString('FreeLibraryVoicesCount', [card.voices])" :class="pill">
          <span class="material-symbols fill" style="font-size: 1.1em; line-height: 1" aria-hidden="true">mic</span>{{ card.voices }}
        </span>
        <span v-if="subseries" role="img" :aria-label="$getString('FreeLibrarySubseries', [subseries])" :class="pill">
          <span class="material-symbols" style="font-size: 1.15em; line-height: 1" aria-hidden="true">account_tree</span><span class="pl-0.5">{{ subseries }}</span>
        </span>
      </div>
      <span v-if="mark" role="img" :aria-label="`${mark.name}: ${$getString('FreeLibraryOfTen', [$freeLibrary.number(mark.value)])}`" :class="pill" class="tabular-nums">
        <span v-if="mark.icon" class="material-symbols fill opacity-80" style="font-size: 1.1em; line-height: 1" aria-hidden="true">{{ mark.icon }}</span>
        <span class="material-symbols fill text-yellow-400" style="font-size: 1.1em; line-height: 1" aria-hidden="true">star</span>{{ $freeLibrary.number(mark.value) }}
      </span>
    </div>
  </div>
</template>

<script>
const PLACES = { community: 0, book: 1, voice: 2 }

/** On the cover of a book or a series: are the files on the server, how many recordings there are, and a rating. */
export default {
  props: {
    items: { type: Array, default: () => [] }, // one book, or the books of a series
    libraryId: { type: String, default: null },
    series: Boolean,
    subseries: { type: Number, default: 0 },
    size: { type: Number, default: 1 },
    sort: { type: String, default: '' },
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
      return this.$freeLibrary.isOurs(this.libraryId) && (this.card || this.mark || this.subseries || this.percent !== null)
    },
    card() {
      return this.series ? null : this.state.cards[this.items[0]] || null
    },
    percent() {
      return this.series ? null : this.state.loading[this.items[0]] ?? null
    },
    /** The rating the shelf is sorted by; otherwise the community's, or this server's if there is none. */
    mark() {
      const by = this.sort.startsWith('freeLibrary.') ? this.sort.slice(12) : null
      const names = { community: this.$strings.FreeLibraryCommunityShort, book: this.$strings.FreeLibraryServerBook, voice: this.$strings.FreeLibraryServerVoice }
      const icons = { community: by ? 'groups' : '', book: 'person', voice: 'mic' }
      for (const kind of by ? [by] : ['community', 'book']) {
        const value = this.average(PLACES[kind])
        if (value) return { value, name: names[kind], icon: icons[kind] }
      }
      return null
    },
    pill() {
      return this.inline ? 'inline-flex items-center' : 'inline-flex items-center rounded-full bg-black/80 text-white leading-none h-[1.6em] px-[0.4em]'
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
