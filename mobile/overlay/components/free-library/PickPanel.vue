<template>
  <modals-fullscreen-modal v-model="show">
    <div role="dialog" aria-modal="true" :aria-label="$strings.FreeLibraryPickTitle" class="w-full h-full flex flex-col" style="padding-top: env(safe-area-inset-top)">
      <div class="flex items-center justify-between pl-5 pr-2 pt-2 pb-1 shrink-0">
        <p class="text-xl font-semibold">{{ $strings.FreeLibraryPickTitle }}</p>
        <div class="flex items-center">
          <button v-if="count" type="button" class="text-sm underline text-fg/80 px-3" style="min-height: 48px" @click="set(null)">{{ $strings.FreeLibraryPickReset }}</button>
          <button type="button" class="flex items-center justify-center" style="width: 48px; height: 48px" :aria-label="$strings.FreeLibraryPickClose" @click="show = false">
            <span class="material-symbols text-3xl" aria-hidden="true">close</span>
          </button>
        </div>
      </div>

      <div class="flex-grow overflow-y-auto px-5 pb-6" style="min-height: 0">
        <p v-if="failed" role="alert" class="text-sm text-error pb-3">{{ $strings.FreeLibraryPickFailed }}</p>
        <section v-for="part in parts" :key="part.kind" :aria-label="part.title" class="border-t border-fg/20 py-4">
          <p class="font-semibold pb-3">{{ part.title }}</p>
          <label v-if="part.find" class="w-full flex items-center bg-primary border border-fg/20 rounded-md px-3 mb-3" style="height: 48px">
            <span class="material-symbols text-2xl text-fg/80 pr-2" aria-hidden="true">search</span>
            <input v-model="find[part.kind]" type="search" :aria-label="part.find" :placeholder="part.find" class="flex-grow bg-transparent outline-none text-base" style="min-width: 0" @input="ask(300)" />
          </label>
          <div class="flex flex-wrap" style="gap: 8px">
            <button
              v-for="one in part.choices"
              :key="one.value"
              type="button"
              :aria-pressed="one.on ? 'true' : 'false'"
              :disabled="one.n === 0 && !one.on"
              class="flex items-center text-left rounded-full border px-4 max-w-full"
              :class="[one.on ? 'border-warning' : 'border-fg/20 bg-primary', one.n === 0 && !one.on ? 'opacity-40' : '']"
              :style="{ minHeight: '48px', background: one.on ? 'rgba(251, 140, 0, 0.18)' : null }"
              @click="set(toggle(part.kind, one))"
            >
              <span v-if="one.on" class="material-symbols text-xl text-warning pr-1" aria-hidden="true">check</span>
              <span style="min-width: 0">{{ one.text }}</span>
              <span v-if="one.n !== undefined" class="text-sm text-fg/80 pl-2">{{ $formatNumber(one.n) }}</span>
            </button>
            <p v-if="part.none" class="text-sm text-fg/80">{{ $strings.FreeLibraryPickNotFound }}</p>
          </div>
        </section>
      </div>

      <div class="bg-primary p-4 shrink-0 border-t border-fg/20" style="padding-bottom: calc(16px + env(safe-area-inset-bottom))">
        <ui-btn color="success" class="w-full text-base" style="height: 52px" @click="show = false">{{ button }}</ui-btn>
      </div>
    </div>
  </modals-fullscreen-modal>
</template>

<script>
/** Choosing books by several conditions at once. The shelf behind it follows every press. */
export default {
  props: {
    value: Boolean
  },
  data() {
    return { counts: null, failed: false, find: { voice: '', genre: '' }, timer: null, turn: 0 }
  },
  watch: {
    value(open) {
      if (!open) return
      this.find = { voice: '', genre: '' }
      this.ask(0)
    },
    libraryId() {
      this.counts = null
    }
  },
  computed: {
    show: {
      get() {
        return this.value
      },
      set(value) {
        this.$emit('input', value)
      }
    },
    libraryId() {
      return this.$store.state.libraries.currentLibraryId
    },
    pick() {
      return this.$freeLibrary.pickOf(this.libraryId)
    },
    count() {
      return this.$freeLibrary.pickChips(this.libraryId).length
    },
    parts() {
      const { counts, pick, $strings } = this
      const plain = (kind, title, name) => ({
        kind,
        title,
        choices: this.$freeLibrary.pickKinds[kind].map((value) => ({ value, text: name(value), n: counts ? counts[kind]?.[value] ?? 0 : undefined, on: kind === 'rating' ? pick.rating === value : pick[kind].includes(value) }))
      })
      const named = (kind, title, find) => {
        const found = counts?.[kind] || []
        const on = new Set(pick[kind].map(({ id }) => id))
        const rows = [...pick[kind].filter(({ id }) => !found.some((one) => one.id === id)), ...found]
        return { kind, title, find, none: !!counts && !!this.find[kind].trim() && !found.some((one) => !one.on), choices: rows.map(({ id, name, n }) => ({ value: id, text: name, n, on: on.has(id) })) }
      }
      const parts = [
        plain('len', $strings.FreeLibraryPickLength, (value) => $strings[`FreeLibraryPickLen_${value}`]),
        plain('has', $strings.FreeLibraryPickHas, (value) => $strings[`FreeLibraryPickHas_${value}`]),
        named('voice', $strings.FreeLibraryPickVoice, $strings.FreeLibraryPickFindVoice),
        named('genre', $strings.FreeLibraryPickGenre, $strings.FreeLibraryPickFindGenre),
        plain('mine', $strings.FreeLibraryPickMine, (value) => $strings[`FreeLibraryPickMine_${value}`])
      ]
      // the catalog may have no ratings
      if (counts?.rating || pick.rating) parts.push(plain('rating', $strings.FreeLibraryPickRating, (value) => this.$getString('FreeLibraryPickFrom', [value])))
      return parts
    },
    button() {
      const total = this.counts?.total
      if (total === undefined) return this.$strings.FreeLibraryPickShowAny
      if (!total) return this.$strings.FreeLibraryPickNothing
      const form = new Intl.PluralRules(this.$languageCodes.current).select(total)
      return this.$getString(this.$strings[`FreeLibraryPickShow_${form}`] ? `FreeLibraryPickShow_${form}` : 'FreeLibraryPickShow_other', [this.$formatNumber(total)])
    }
  },
  methods: {
    toggle(kind, { value, text }) {
      const { pick } = this
      if (kind === 'rating') return { ...pick, rating: pick.rating === value ? null : value }
      if (kind === 'voice' || kind === 'genre') return { ...pick, [kind]: pick[kind].some(({ id }) => id === value) ? pick[kind].filter(({ id }) => id !== value) : [...pick[kind], { id: value, name: text }] }
      return { ...pick, [kind]: pick[kind].includes(value) ? pick[kind].filter((one) => one !== value) : [...pick[kind], value] }
    },
    set(pick) {
      this.$freeLibrary.setPick(this.libraryId, pick)
      this.ask(0)
    },
    /** How many books every condition would leave; the numbers on the screen stay until the answer comes. */
    ask(wait) {
      clearTimeout(this.timer)
      const mine = ++this.turn
      this.timer = setTimeout(async () => {
        const counts = await this.$freeLibrary.pickCounts(this.libraryId, this.$store.getters['user/getUserSetting']('mobileFilterBy'), this.find).catch(() => null)
        if (mine !== this.turn) return
        this.failed = !counts
        if (counts) this.counts = counts
      }, wait)
    }
  },
  beforeDestroy() {
    clearTimeout(this.timer)
    this.turn += 1
  }
}
</script>
