<template>
  <button type="button" class="relative flex-1 min-w-0 flex items-center overflow-hidden rounded-lg px-3 text-left text-white shadow-md disabled:opacity-60" style="min-height: 58px; gap: 8px" :style="{ backgroundColor: color }" :disabled="tile.disabled" :aria-label="tile.label" @click="$emit('press')">
    <span v-if="tile.loading >= 0" class="absolute inset-y-0 left-0 bg-white/20 transition-[width] duration-300" :style="{ width: tile.loading + '%' }" aria-hidden="true" />
    <span class="material-symbols fill relative shrink-0" style="font-size: 26px" :class="tile.busy ? 'animate-pulse' : ''" aria-hidden="true">{{ tile.icon }}</span>
    <span class="relative min-w-0">
      <span class="block truncate font-semibold leading-5">{{ tile.title }}</span>
      <span v-if="tile.details" class="block truncate text-xs tabular-nums">{{ tile.details }}</span>
    </span>
    <span v-if="tile.progress" class="absolute bottom-0 left-0 bg-yellow-400" style="height: 4px" :style="{ width: Math.max(3, 100 * tile.progress) + '%' }" aria-hidden="true" />
  </button>
</template>

<script>
/** A big button on the page of a book: what it does, and below it where the listener or reader has stopped. */
export default {
  props: {
    /** { icon, title, details, label?, progress: 0..1, loading: percent or -1, busy, disabled } */
    tile: { type: Object, required: true },
    color: { type: String, required: true }
  }
}
</script>
