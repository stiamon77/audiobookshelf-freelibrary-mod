<template>
  <section v-if="items.length" class="w-full py-3">
    <h2 class="text-base font-semibold pb-2">{{ $strings.FreeLibrarySimilar }}</h2>
    <div class="flex overflow-x-auto -mx-3 px-3 pb-2" style="gap: 12px">
      <div v-for="(item, index) in items" :key="item.id" class="shrink-0" :style="{ width: `${WIDTH}px` }">
        <cards-lazy-book-card :index="index" :book-mount="item" :width="WIDTH" :height="WIDTH * ratio" :book-cover-aspect-ratio="ratio" class="relative" />
        <p class="text-sm leading-tight pt-1.5 line-clamp-2">{{ item.media.metadata.title }}</p>
        <p class="text-xs text-fg-muted truncate pt-0.5">{{ item.media.metadata.authorName }}</p>
      </div>
    </div>
  </section>
</template>

<script>
/** On the page of a book: books like it */
export default {
  props: {
    items: { type: Array, required: true }
  },
  data() {
    return { WIDTH: 144 }
  },
  computed: {
    ratio() {
      return this.$store.getters['libraries/getBookCoverAspectRatio']
    }
  }
}
</script>
