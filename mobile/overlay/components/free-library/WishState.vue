<template>
  <span v-if="look" class="inline-flex items-center align-bottom pl-2" :class="look.tone" style="gap: 3px; font-size: 12px">
    <span class="material-symbols fill" style="font-size: 1.3em; line-height: 1" aria-hidden="true">{{ look.icon }}</span>
    {{ look.text }}
  </span>
</template>

<script>
/** A book of the list "Want to listen": is it here, and if not, when does it come? */
export default {
  props: {
    itemId: String
  },
  computed: {
    look() {
      const list = this.$freeLibrary.state.wishes
      const book = list?.items[this.itemId]
      const { $strings, $getString, $freeLibrary } = this
      if (!book || ['own', 'text'].includes(book.state)) return null
      if (book.state === 'audio') return { icon: 'check_circle', tone: 'text-success', text: $strings.FreeLibraryWishReady }
      if (book.state === 'loading') return { icon: 'downloading', tone: 'text-yellow-400', text: $getString('FreeLibraryLoadingShort', [book.percent || 0]) }
      if (book.state === 'queued') return { icon: 'schedule', tone: 'text-yellow-400', text: $strings.FreeLibraryCardQueued }
      if (book.error) return { icon: 'error', tone: 'text-warning', text: book.error === 'low_space' ? $strings.FreeLibraryWishNoRoom : $strings.FreeLibraryWishFailed }
      if (list.next) return { icon: 'bedtime', tone: 'text-yellow-400', text: `${$strings.FreeLibraryAtNight} · ${$freeLibrary.size(book.size)}` }
      return { icon: 'cloud_download', tone: 'text-fg/80', text: $freeLibrary.size(book.size) }
    }
  }
}
</script>
