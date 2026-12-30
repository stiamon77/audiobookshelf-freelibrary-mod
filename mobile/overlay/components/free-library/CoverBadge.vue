<template>
  <div class="absolute inset-x-0 bottom-0 z-20 pointer-events-none">
    <div class="flex p-2" style="gap: 6px">
      <span v-if="icon" role="img" :aria-label="label" class="h-7 w-7 rounded-full bg-black/70 flex items-center justify-center" :class="info.state === 'audio' ? 'text-green-400' : 'text-white'">
        <span class="material-symbols text-lg" :class="info.state === 'audio' ? 'fill' : ''" aria-hidden="true">{{ icon }}</span>
      </span>
      <span v-if="voices > 1" role="img" :aria-label="$getString('FreeLibraryVoicesCount', [voices])" class="h-7 px-2 rounded-full bg-black/70 text-white text-sm flex items-center">
        <span class="material-symbols fill text-base pr-0.5" aria-hidden="true">mic</span>{{ voices }}
      </span>
    </div>
  </div>
</template>

<script>
export default {
  props: {
    info: { type: Object, required: true },
    voices: { type: Number, default: 0 }
  },
  computed: {
    icon() {
      return { audio: 'cloud_done', own: null, stub: 'cloud_off' }[this.info.state] ?? (this.info.state === 'own' ? null : 'cloud_download')
    },
    label() {
      return this.info.state === 'audio' ? this.$strings.FreeLibraryCardAudio : this.$strings.FreeLibraryCardStub
    }
  }
}
</script>
