<template>
  <p v-if="marks.length" class="flex justify-center items-center text-white tabular-nums" style="gap: 0.6em" :style="{ fontSize: `${0.7 * size}rem` }">
    <span v-for="mark in marks" :key="mark.icon" role="img" :aria-label="`${mark.name}: ${$getString('FreeLibraryOfTen', [$freeLibrary.number(mark.value)])}`" class="inline-flex items-center">
      <span class="material-symbols fill opacity-70" :style="{ fontSize: mark.icon === 'groups' ? '1.5em' : '1.25em', lineHeight: 1 }" aria-hidden="true">{{ mark.icon }}</span>
      <span class="material-symbols fill text-yellow-400" style="font-size: 0.9em; line-height: 1; margin-inline: -0.07em 0.1em" aria-hidden="true">star</span>{{ $freeLibrary.number(mark.value) }}
    </span>
  </p>
</template>

<script>
/** Under the name of an author: the average of the books, by the community and by this server. */
export default {
  props: {
    name: { type: String, default: '' },
    libraryId: { type: String, default: null },
    size: { type: Number, default: 1 }
  },
  data() {
    return { found: null }
  },
  watch: {
    name: { immediate: true, handler: 'load' }
  },
  computed: {
    marks() {
      if (!this.found || !this.$freeLibrary.isOurs(this.libraryId)) return []
      return [
        { icon: 'groups', name: this.$strings.FreeLibraryCommunityShort, value: this.found[0] },
        { icon: 'person', name: this.$strings.FreeLibraryServerBook, value: this.found[1] }
      ].filter((mark) => mark.value)
    }
  },
  methods: {
    async load() {
      const name = this.name
      const found = (await this.$freeLibrary.authors())[name] || null
      if (name === this.name) this.found = found
    }
  }
}
</script>
