<template>
  <section class="pt-3">
    <div class="flex items-center border-b border-fg/20" :style="{ paddingLeft: `${level * 12}px` }">
      <button type="button" class="flex items-center flex-grow min-w-0 text-left" style="min-height: 44px" :aria-expanded="open ? 'true' : 'false'" @click="open = !open">
        <span class="material-symbols text-2xl shrink-0" aria-hidden="true">{{ open ? 'expand_more' : 'chevron_right' }}</span>
        <span class="font-semibold leading-5">{{ node.name }}</span>
        <span class="text-sm text-fg/80 pl-2 shrink-0">{{ node.count }}</span>
      </button>
      <nuxt-link v-if="node.id" :to="`/bookshelf/series/${node.id}`" class="w-11 h-11 shrink-0 flex items-center justify-center" :aria-label="$getString('FreeLibraryOpenSeries', [node.name])">
        <span class="material-symbols text-xl text-fg/70" aria-hidden="true">arrow_forward</span>
      </nuxt-link>
    </div>
    <div v-if="open">
      <free-library-series-books v-if="node.items.length" :items="node.items" class="pt-3" />
      <free-library-series-section v-for="child in node.series" :key="child.id || child.name" :node="child" :level="level + 1" />
    </div>
  </section>
</template>

<script>
export default {
  name: 'FreeLibrarySeriesSection',
  props: {
    node: { type: Object, required: true },
    level: { type: Number, default: 0 }
  },
  data() {
    return { open: true }
  }
}
</script>
