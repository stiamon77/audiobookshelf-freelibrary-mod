<template>
  <modals-modal v-model="show" :width="380" height="100%">
    <div class="w-full h-full overflow-hidden absolute top-0 left-0 flex items-center justify-center" @click="show = false">
      <div role="dialog" :aria-label="$strings.FreeLibraryAddToStopList" class="w-full overflow-x-hidden overflow-y-auto bg-primary rounded-lg border border-fg/20 px-4 py-4" style="max-height: 80%" @click.stop>
        <p class="text-lg font-semibold">{{ $strings.FreeLibraryAddToStopList }}</p>
        <p class="text-sm text-fg/80 py-2">{{ $strings.FreeLibraryStopHelp }}</p>
        <button v-for="choice in choices" :key="choice.kind" type="button" role="checkbox" :aria-checked="picked.includes(choice.kind) ? 'true' : 'false'" class="w-full flex items-center text-left border-t border-fg/20 py-2" style="min-height: 56px" @click="toggle(choice.kind)">
          <span class="material-symbols text-2xl pr-3" :class="picked.includes(choice.kind) ? 'fill text-yellow-400' : 'text-fg/70'" aria-hidden="true">{{ picked.includes(choice.kind) ? 'check_box' : 'check_box_outline_blank' }}</span>
          <span class="min-w-0">
            <span class="block leading-5">{{ choice.text }}</span>
            <span class="block text-xs text-fg/80">{{ choice.name }}</span>
          </span>
        </button>
        <div class="flex justify-end pt-3 border-t border-fg/20" style="gap: 8px">
          <ui-btn :padding-x="4" :disabled="busy" @click="show = false">{{ $strings.ButtonCancel }}</ui-btn>
          <ui-btn color="success" :padding-x="4" :loading="busy" :disabled="!picked.length" :class="picked.length ? '' : 'opacity-50'" @click="$emit('hide', picked)">{{ $strings.FreeLibraryStop }}</ui-btn>
        </div>
      </div>
    </div>
  </modals-modal>
</template>

<script>
export default {
  props: {
    value: Boolean,
    entries: { type: Array, default: () => [] },
    busy: Boolean
  },
  data() {
    return { picked: [] }
  },
  watch: {
    value(open) {
      if (open) this.picked = []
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
    choices() {
      const names = (kind) =>
        this.entries
          .filter((entry) => entry.kind === kind)
          .map((entry) => entry.name)
          .join(', ')
      return [
        { kind: 'book', text: this.$strings.FreeLibraryStopBook, name: names('book') },
        { kind: 'author', text: this.$strings.FreeLibraryStopAuthor, name: names('author') },
        { kind: 'narrator', text: this.$strings.FreeLibraryStopNarrator, name: names('narrator') },
        ...this.entries.filter((entry) => entry.kind === 'genre').map((entry) => ({ kind: `genre:${entry.id}`, text: this.$strings.FreeLibraryStopGenre, name: entry.name }))
      ].filter((choice) => choice.name)
    }
  },
  methods: {
    toggle(kind) {
      this.picked = this.picked.includes(kind) ? this.picked.filter((other) => other !== kind) : [...this.picked, kind]
    }
  }
}
</script>
