<template>
  <modals-modal v-model="show" :width="380" height="100%">
    <div class="w-full h-full overflow-hidden absolute top-0 left-0 flex items-center justify-center" @click="show = false">
      <div role="dialog" :aria-label="title" class="w-full overflow-x-hidden overflow-y-auto bg-primary rounded-lg border border-fg/20 px-4 py-4" style="max-height: 80%" @click.stop>
        <p class="text-lg font-semibold pb-2">{{ title }}</p>
        <div v-for="mark in marks" :key="mark.kind" class="py-3 border-t border-fg/20">
          <div class="flex items-center h-11">
            <span class="material-symbols fill text-xl text-fg/70 pr-2" aria-hidden="true">{{ mark.icon }}</span>
            <p class="flex-grow">{{ mark.name }}</p>
            <p class="text-2xl font-semibold tabular-nums w-8 text-center">{{ preview[mark.kind] || mark.mine || '–' }}</p>
            <button v-if="mark.mine" type="button" :aria-label="$strings.FreeLibraryClearRating" class="w-11 h-11 -mr-2 flex items-center justify-center text-fg/70" :disabled="busy" @click="$emit('rate', { kind: mark.kind, value: 0 })">
              <span class="material-symbols text-xl" aria-hidden="true">close</span>
            </button>
          </div>
          <free-library-stars :label="mark.name" :value="mark.mine" :disabled="busy" @rate="(value) => $emit('rate', { kind: mark.kind, value })" @preview="(value) => $set(preview, mark.kind, value)" />
          <p class="text-sm text-fg/80 text-center pt-1">{{ mark.note }}</p>
        </div>
        <div class="flex items-center pt-3 border-t border-fg/20">
          <p class="text-xs text-fg/80 flex-grow pr-2">{{ $strings.FreeLibraryStarsHelp }}</p>
          <ui-btn :padding-x="4" @click="show = false">{{ $strings.FreeLibraryClose }}</ui-btn>
        </div>
      </div>
    </div>
  </modals-modal>
</template>

<script>
export default {
  props: {
    value: Boolean,
    info: { type: Object, required: true },
    title: { type: String, default: '' },
    narrators: { type: Array, default: () => [] },
    busy: Boolean
  },
  data() {
    return { preview: {} }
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
    marks() {
      const { book, voice } = this.info
      const average = (mark) => (mark.votes > (mark.mine ? 1 : 0) && mark.average !== null ? this.$getString('FreeLibraryAverage', [this.$freeLibrary.number(mark.average), mark.votes]) : '')
      return [
        book && { kind: 'book', icon: 'person', name: this.$strings.FreeLibraryMyBook, mine: book.mine, note: average(book) },
        voice && {
          kind: 'voice',
          icon: 'mic',
          name: this.$strings.FreeLibraryMyVoice,
          mine: voice.mine,
          note: [this.narrators.length ? this.$getString('FreeLibraryReadBy', [this.narrators.join(', ')]) : '', average(voice)].filter(Boolean).join('. ')
        }
      ].filter(Boolean)
    }
  }
}
</script>
