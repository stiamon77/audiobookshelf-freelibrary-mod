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
        <span class="material-symbols fill text-xl pr-0.5" :class="mark.value ? 'text-yellow-400' : 'text-fg/30'" aria-hidden="true">star</span>
        {{ mark.value ? $freeLibrary.number(mark.value) : '–' }}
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
      const mark = (icon, name, value, mine) => ({ icon, name, value, mine, label: `${name}: ${value ? this.$getString('FreeLibraryOfTen', [this.$freeLibrary.number(value)]) : this.$strings.FreeLibraryNotRated}` })
      return [
        community && mark('groups', this.$strings.FreeLibraryCommunityShort, community.rating, false),
        book && mark('person', this.$strings.FreeLibraryMineBook, book.mine, true),
        voice && mark('mic', this.$strings.FreeLibraryMineVoice, voice.mine, true)
      ].filter(Boolean)
    }
  }
}
</script>
