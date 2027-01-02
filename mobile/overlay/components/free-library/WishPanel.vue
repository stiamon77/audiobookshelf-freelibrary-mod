<template>
  <div v-if="list" role="status" class="flex items-center justify-between px-3 mt-4" style="gap: 12px">
    <p class="text-sm leading-5">
      <span class="block font-semibold">{{ title }}</span>
      <span v-if="list.left" class="text-fg/80">{{ $getString('FreeLibraryWishCount', [list.left, $freeLibrary.size(list.size)]) }}</span>
    </p>
    <ui-btn v-if="list.left && list.can_download" color="primary" class="shrink-0 text-sm" :padding-x="4" style="min-height: 44px" :loading="busy" @click="now">{{ $strings.FreeLibraryWishNow }}</ui-btn>
  </div>
</template>

<script>
const POLL_MS = 5000
const SLOW_MS = 60_000

/** On the page of the playlist "Want to listen": when its books are downloaded, how much that is, and "now". */
export default {
  props: {
    playlistId: String,
    libraryId: String,
    items: { type: Array, default: () => [] }
  },
  data() {
    return { busy: false, timer: null }
  },
  computed: {
    list() {
      const list = this.$freeLibrary.state.wishes
      const night = list?.playlist === this.playlistId && Object.values(list.items).some(({ state }) => state !== 'text' && state !== 'own')
      return night ? list : null // a text does not come at night
    },
    going() {
      return Object.values(this.list?.items || {}).some(({ state }) => state === 'loading' || state === 'queued')
    },
    title() {
      const { list, $strings } = this
      if (!list.left) return this.going ? $strings.FreeLibraryWishGoing : $strings.FreeLibraryWishAllHere
      if (!list.next) return $strings.FreeLibraryWishNoNight
      const time = new Intl.DateTimeFormat(this.$languageCodes.current, { timeStyle: 'short' }).format(list.next * 1000)
      return this.$getString('FreeLibraryWishPlan', [time])
    },
    books() {
      return this.items.map(({ libraryItemId }) => libraryItemId).join()
    }
  },
  watch: {
    books: 'load'
  },
  methods: {
    async load() {
      clearTimeout(this.timer)
      if (!document.hidden && (await this.$freeLibrary.library())?.library_id === this.libraryId) await this.$freeLibrary.loadWishes()
      clearTimeout(this.timer) // another question may have been answered meanwhile
      if (this._isDestroyed) this.$freeLibrary.state.wishes = null
      else this.timer = setTimeout(this.load, this.going || document.hidden ? POLL_MS : SLOW_MS)
    },
    async now() {
      this.busy = true
      const ids = Object.entries(this.list.items)
        .filter(([, { state }]) => state === 'stub')
        .map(([id]) => id)
      await this.$freeLibrary.downloadMany(ids).catch(() => this.$toast.error(this.$strings.FreeLibraryFailed))
      await this.load()
      this.busy = false
    }
  },
  mounted() {
    this.load()
  },
  beforeDestroy() {
    clearTimeout(this.timer)
    this.$freeLibrary.state.wishes = null
  }
}
</script>
