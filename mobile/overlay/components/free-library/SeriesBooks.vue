<template>
  <div class="flex flex-wrap" :style="{ gap: `${GAP}px` }">
    <div v-for="(item, index) in items" :key="item.id" :style="{ width: `${width}px` }">
      <cards-lazy-book-card :index="index" :book-mount="item" :width="width" :height="width * ratio" :book-cover-aspect-ratio="ratio" show-sequence class="relative" />
      <p class="text-sm leading-tight pt-1 line-clamp-2">{{ item.media.metadata.title }}</p>
    </div>
  </div>
</template>

<script>
export default {
  props: {
    items: { type: Array, required: true }
  },
  data() {
    return { GAP: 16, room: window.innerWidth - 24 }
  },
  computed: {
    ratio() {
      return this.$store.getters['libraries/getBookCoverAspectRatio']
    },
    /** Two in a row on a phone, more on a tablet */
    width() {
      const row = Math.max(2, Math.floor((this.room + this.GAP) / (190 + this.GAP)))
      return Math.floor((this.room - this.GAP * (row - 1)) / row)
    }
  },
  methods: {
    resized() {
      this.room = window.innerWidth - 24
    }
  },
  mounted() {
    window.addEventListener('resize', this.resized)
  },
  beforeDestroy() {
    window.removeEventListener('resize', this.resized)
  }
}
</script>
