<template>
  <div v-if="marks.length" class="grid mt-4" style="gap: 8px" :style="{ gridTemplateColumns: `repeat(${marks.length}, minmax(0, 1fr))` }">
    <component
      :is="mark.mine ? 'button' : 'div'"
      v-for="mark in marks"
      :key="mark.name"
      :type="mark.mine ? 'button' : null"
      :aria-label="mark.label"
      class="flex flex-col items-center justify-center rounded-md py-2"
      :class="mark.mine ? 'bg-primary border border-fg/30 shadow-md' : 'bg-primary/50'"
      style="min-height: 68px"
      @click="mark.mine && $emit('open')"
    >
      <span class="flex items-center text-lg font-semibold leading-6 tabular-nums">
        <span class="material-symbols fill text-xl text-fg/70 pr-1" aria-hidden="true">{{ mark.icon }}</span>
        {{ mark.value ? $freeLibrary.number(mark.value) : '–' }}
      </span>
      <span class="flex pt-1" dir="ltr" style="font-size: 1.2rem; line-height: 1" aria-hidden="true">
        <span v-for="below in [0, 2, 4, 6, 8]" :key="below" class="relative block">
          <span class="material-symbols fill block text-fg/25" style="font-size: inherit">star</span>
          <span class="absolute inset-y-0 left-0 overflow-hidden" :style="{ width: width(mark.value, below) }"><span class="material-symbols fill block text-yellow-400" style="font-size: inherit">star</span></span>
        </span>
      </span>
      <span class="text-fg/80 text-xs pt-1">{{ mark.name }}</span>
    </component>
  </div>
</template>

<script>
/** The community, my rating of the book and of the recording in one row; a press on mine opens the stars. */
export default {
  props: {
    info: { type: Object, required: true }
  },
  computed: {
    marks() {
      const { community, book, voice } = this.info
      const mark = (icon, name, value, mine, full = name) => ({ icon, name, value, mine, label: `${full}: ${value ? this.$getString('FreeLibraryOfTen', [this.$freeLibrary.number(value)]) : this.$strings.FreeLibraryNotRated}` })
      return [
        community && mark('groups', this.$strings.FreeLibraryCommunityShort, community.rating, false),
        book && mark('person', this.$strings.FreeLibraryMine, book.mine, true, this.$strings.FreeLibraryMyBook),
        voice && mark('mic', this.$strings.FreeLibraryMine, voice.mine, true, this.$strings.FreeLibraryMyVoice)
      ].filter(Boolean)
    }
  },
  methods: {
    /** How much of the star that begins at `below` is filled; the glyph has empty edges */
    width(value, below) {
      const fill = Math.min(1, Math.max(0, ((value || 0) - below) / 2))
      return (fill <= 0 ? 0 : fill >= 1 ? 100 : 10 + fill * 80) + '%'
    }
  }
}
</script>
