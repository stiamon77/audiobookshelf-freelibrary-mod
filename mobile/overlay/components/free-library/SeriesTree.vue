<template>
  <div class="w-full px-3 pb-6">
    <nav v-for="(way, index) in above" :key="index" :aria-label="$strings.FreeLibraryAbove" class="pt-2 text-sm leading-8">
      <template v-for="(step, at) in way">
        <nuxt-link v-if="step.id" :key="at" :to="`/bookshelf/series/${step.id}`" class="underline">{{ step.name }}</nuxt-link><span v-else :key="at">{{ step.name }}</span><span :key="`${at}-to`" class="text-fg-muted"> › </span>
      </template>
      <span>{{ tree.name }}</span>
    </nav>
    <free-library-series-books v-if="tree.items.length" :items="tree.items" class="pt-3" />
    <free-library-series-section v-for="node in tree.series" :key="node.id || node.name" :node="node" :level="0" />
  </div>
</template>

<script>
/** The page of a series that has others inside or is a part of one. */
export default {
  props: {
    tree: { type: Object, required: true },
    above: { type: Array, default: () => [] }
  },
  watch: {
    tree: { immediate: true, handler: 'tell' }
  },
  methods: {
    /** The bar above shows the number of books, and no buttons that are for a plain shelf. */
    tell() {
      this.$freeLibrary.state.nested = true
      this.$nextTick(() => this.$eventBus.$emit('bookshelf-total-entities', this.tree.count))
    }
  },
  mounted() {
    this.tell()
  },
  beforeDestroy() {
    this.$freeLibrary.state.nested = false
  }
}
</script>
