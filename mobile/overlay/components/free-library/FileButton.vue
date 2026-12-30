<template>
  <ui-btn v-if="info.state === 'stub'" color="success" class="flex items-center justify-center flex-grow mx-1" :padding-x="4" :loading="busy" @click="$emit('download')">
    <span class="material-symbols text-2xl" aria-hidden="true">cloud_download</span>
    <span class="px-2 text-sm">{{ $strings.FreeLibraryDownloadBook }} · {{ $freeLibrary.size(info.size) }}</span>
  </ui-btn>
  <button v-else type="button" class="relative flex-grow mx-1 h-11 overflow-hidden rounded-md border border-border bg-primary text-fg text-sm" :disabled="busy || !info.can_cancel" @click="$emit('cancel')">
    <span class="absolute inset-y-0 left-0 bg-success/40 transition-[width] duration-300" :style="{ width: percent + '%' }" aria-hidden="true" />
    <span class="relative flex items-center justify-between px-3">
      <span v-if="info.can_cancel" class="flex items-center"><span class="material-symbols text-xl pr-1" aria-hidden="true">close</span>{{ $strings.FreeLibraryCancelShort }}</span>
      <span role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="percent">{{ text }}</span>
    </span>
  </button>
</template>

<script>
/** Takes the place of "Play" while the files of the book are not on the server. */
export default {
  props: {
    info: { type: Object, required: true },
    busy: Boolean
  },
  computed: {
    percent() {
      const { done, total } = this.info.current || {}
      return total ? Math.min(99, Math.floor((100 * done) / total)) : 0
    },
    text() {
      if (this.info.state === 'queued' || !this.info.current?.total) return this.$strings.FreeLibraryCardQueued
      return this.$getString('FreeLibraryLoadingFacts', [this.percent, this.$freeLibrary.size(this.info.current.done), this.$freeLibrary.size(this.info.current.total)])
    }
  }
}
</script>
