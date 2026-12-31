<template>
  <span role="img" :aria-label="label" class="inline-flex items-center justify-center rounded-full leading-none" :class="plain ? '' : 'bg-black/70'" :style="{ gap: '0.15em', padding: count > 1 && !plain ? '0 0.4em' : 0 }">
    <span class="material-symbols" :class="here ? 'fill' : ''" :style="{ fontSize: '1.15em', lineHeight: 1, color: here ? (kind === 'text' ? '#7dbdff' : '#4ade80') : '#e5e5e5' }" aria-hidden="true">{{ kind === 'text' ? 'menu_book' : 'headphones' }}</span>
    <span v-if="count > 1" class="text-white" aria-hidden="true">{{ count }}</span>
  </span>
</template>

<script>
/** Headphones: the book can be listened to; a book: it can be read. Colored when it is on the server, white when it has to be downloaded. */
export default {
  props: {
    /** 'sound' or 'text' */
    kind: { type: String, required: true },
    /** 'here' or 'away' */
    state: { type: String, required: true },
    count: { type: Number, default: 0 },
    /** without the dark oval, for a line of text */
    plain: Boolean
  },
  computed: {
    here() {
      return this.state === 'here'
    },
    label() {
      const name = this.$strings[`FreeLibrary${this.kind === 'text' ? 'Text' : 'Sound'}${this.here ? 'Here' : 'Away'}`]
      return this.count > 1 ? `${name}. ${this.$getString('FreeLibraryVoicesCount', [this.count])}` : name
    }
  }
}
</script>
