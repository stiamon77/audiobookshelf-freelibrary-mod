<template>
  <div
    role="slider"
    tabindex="0"
    dir="ltr"
    :aria-label="label"
    aria-valuemin="0"
    aria-valuemax="10"
    :aria-valuenow="value"
    class="flex w-max mx-auto select-none"
    style="touch-action: pan-y; font-size: 3.75rem; line-height: 1"
    @pointerdown="press"
    @pointermove="move"
    @pointerup="release"
    @pointercancel="drop"
    @keydown="key"
  >
    <span v-for="below in [0, 2, 4, 6, 8]" :key="below" class="relative block pointer-events-none" aria-hidden="true">
      <span class="material-symbols fill block text-fg/25" style="font-size: inherit">star</span>
      <span class="absolute inset-y-0 left-0 overflow-hidden" :style="{ width: width(below) }"><span class="material-symbols fill block text-yellow-400" style="font-size: inherit">star</span></span>
    </span>
  </div>
</template>

<script>
/** Five stars, two points each. A tap sets the rating; a finger may also be drawn along them. */
export default {
  props: {
    label: { type: String, required: true },
    value: { type: Number, default: 0 },
    disabled: Boolean
  },
  data() {
    return { preview: null }
  },
  methods: {
    width(below) {
      const fill = Math.min(1, Math.max(0, ((this.preview ?? this.value) - below) / 2))
      return (fill <= 0 ? 0 : fill >= 1 ? 100 : 10 + fill * 80) + '%'
    },
    show(value) {
      if (value === this.preview) return
      this.preview = value
      this.$emit('preview', value)
    },
    at(event) {
      const box = this.$el.getBoundingClientRect()
      return Math.min(10, Math.max(1, Math.ceil(((event.clientX - box.left) / box.width) * 10)))
    },
    press(event) {
      if (this.disabled) return
      this.$el.setPointerCapture?.(event.pointerId)
      this.show(this.at(event))
    },
    move(event) {
      if (this.preview !== null) this.show(this.at(event))
    },
    release() {
      const value = this.preview
      if (value === null) return
      if (value !== this.value) this.$emit('rate', value)
      this.show(null)
    },
    drop() {
      this.show(null)
    },
    key(event) {
      const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key]
      if (!step || this.disabled) return
      event.preventDefault()
      const value = this.value + step
      if (value >= 0 && value <= 10) this.$emit('rate', value)
    }
  }
}
</script>
