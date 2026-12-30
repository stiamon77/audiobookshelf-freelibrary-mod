<template>
  <div class="w-full h-full overflow-y-auto px-4 py-4">
    <h1 class="text-xl font-semibold">{{ $strings.FreeLibraryStopList }}</h1>
    <p class="text-sm text-fg/80 pt-1 pb-4">{{ $strings.FreeLibraryStopListHelp }}</p>

    <div v-if="!lists" class="py-10 flex justify-center">
      <p v-if="failed" role="status">{{ $strings.FreeLibraryFailed }}</p>
      <widgets-loading-spinner v-else />
    </div>
    <p v-else-if="!lists.own" role="status">{{ $strings.FreeLibraryStopsOff }}</p>
    <template v-else>
      <p v-if="lists.blocked" role="status" class="text-sm border border-warning rounded-md p-3 mb-4">{{ $strings.FreeLibraryStopsBlocked }}</p>

      <label class="block text-sm pb-1" for="stop-search">{{ $strings.FreeLibraryStopsSearch }}</label>
      <div class="relative">
        <input id="stop-search" v-model="text" type="text" inputmode="search" autocomplete="off" class="w-full h-11 rounded-md bg-primary border border-fg/30 px-3 text-base text-fg outline-none focus:border-yellow-400" @input="typed" />
      </div>
      <ul v-if="text.trim()" class="rounded-md border border-fg/20 mt-2 px-3">
        <li v-if="!found.length" class="py-3 text-sm" role="status">{{ searching ? $strings.MessageFetching : $strings.FreeLibraryStopsNothing }}</li>
        <li v-for="entry in found" :key="keyOf(entry)" class="flex items-center border-b border-fg/10 last:border-0" style="min-height: 52px">
          <span class="material-symbols text-xl text-fg/70 pr-3" aria-hidden="true">{{ ICONS[entry.kind] }}</span>
          <span class="flex-grow min-w-0"><span class="block leading-5">{{ entry.name }}</span><span class="block text-xs text-fg/80">{{ kindName(entry.kind) }}</span></span>
          <ui-btn small :padding-x="3" class="h-11 shrink-0" :loading="busy === keyOf(entry)" :disabled="!!busy" @click="change(entry, !has(entry))">{{ has(entry) ? $strings.FreeLibraryStopBack : $strings.FreeLibraryStop }}</ui-btn>
        </li>
      </ul>

      <p class="text-sm text-fg/80 pt-5" role="status">{{ busy ? $strings.FreeLibraryStopsWorking : $getString('FreeLibraryStopsCount', [lists.hidden]) }}</p>
      <p v-if="!lists.mine.length" class="py-6 text-center">{{ $strings.FreeLibraryStopsEmpty }}</p>
      <section v-for="group in groups" :key="group.kind" class="pt-4">
        <h2 class="text-sm uppercase text-fg/80">{{ group.name }}</h2>
        <ul>
          <li v-for="entry in group.entries" :key="keyOf(entry)" class="flex items-center border-b border-fg/20" style="min-height: 56px">
            <span class="material-symbols text-xl text-fg/70 pr-3" aria-hidden="true">{{ ICONS[entry.kind] }}</span>
            <span class="flex-grow min-w-0 leading-5">{{ entry.name }}</span>
            <ui-btn small :padding-x="3" class="h-11 shrink-0" :loading="busy === keyOf(entry)" :disabled="!!busy" @click="change(entry, false)">{{ $strings.FreeLibraryStopBack }}</ui-btn>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<script>
const ICONS = { book: 'book_2', author: 'person', narrator: 'mic', genre: 'category' }

/** The listener's own stop list: what is hidden from him, with a way back. */
export default {
  data() {
    return { ICONS, lists: null, failed: false, text: '', found: [], searching: false, busy: null, timer: null }
  },
  computed: {
    groups() {
      return Object.keys(ICONS)
        .map((kind) => ({ kind, name: this.kindName(kind, true), entries: this.lists.mine.filter((entry) => entry.kind === kind) }))
        .filter((group) => group.entries.length)
    }
  },
  methods: {
    keyOf: (entry) => `${entry.kind} ${entry.id}`,
    kindName(kind, many = false) {
      return this.$strings[`FreeLibraryKind_${kind}${many ? 's' : ''}`]
    },
    has(entry) {
      return this.lists.mine.some((other) => this.keyOf(other) === this.keyOf(entry))
    },
    typed() {
      clearTimeout(this.timer)
      const text = this.text.trim()
      this.searching = !!text
      if (!text) {
        this.found = []
        return
      }
      this.timer = setTimeout(async () => {
        const found = await this.$freeLibrary.search(text).catch(() => [])
        if (text !== this.text.trim()) return
        this.found = found
        this.searching = false
      }, 300)
    },
    async change(entry, on) {
      this.busy = this.keyOf(entry)
      try {
        await this.$hapticsImpact()
        this.lists = await this.$freeLibrary.setStop(entry, on)
      } catch (error) {
        console.error('[freeLibrary]', error)
        this.$toast.error(this.$strings.FreeLibraryFailed)
      } finally {
        this.busy = null
      }
    }
  },
  async mounted() {
    this.lists = await this.$freeLibrary.stops().catch(() => null)
    this.failed = !this.lists
  },
  beforeDestroy() {
    clearTimeout(this.timer)
  }
}
</script>
