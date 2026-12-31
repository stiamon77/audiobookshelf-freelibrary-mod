<template>
  <div class="absolute inset-x-0 bottom-0 z-20 pointer-events-none">
    <div class="flex p-2" style="gap: 6px">
      <free-library-media-mark v-if="sound" kind="sound" :state="sound" :count="voices" style="font-size: 16px; height: 28px; min-width: 28px" />
      <free-library-media-mark v-if="text" kind="text" :state="text" style="font-size: 16px; height: 28px; min-width: 28px" />
    </div>
  </div>
</template>

<script>
/** On the cover on the page of a book. 'here', 'away' or null: there is none */
export default {
  props: {
    sound: { type: String, default: null },
    text: { type: String, default: null },
    voices: { type: Number, default: 0 }
  }
}
</script>
