<template>
  <div>
    <p class="text-fg-muted uppercase text-sm">{{ $strings.FreeLibraryOtherVoices }}</p>
    <ul>
      <li v-for="voice in list" :key="voice.item" class="flex items-center border-b border-fg/20" style="min-height: 52px">
        <button type="button" class="w-11 h-11 -ml-2 shrink-0 flex items-center justify-center" :class="voice.away ? 'text-fg/70' : 'text-success'" :aria-label="voice.text ? $strings.FreeLibraryOpenText : voice.away ? $getString('FreeLibraryOpenVoice', [voice.name]) : $getString('FreeLibraryListenTo', [voice.name])" @click="voice.away || voice.text ? open(voice) : $emit('play', voice)">
          <span class="material-symbols text-2xl" :class="voice.away ? '' : 'fill'" aria-hidden="true">{{ voice.text ? 'menu_book' : voice.away ? 'cloud_download' : isPlaying(voice) ? 'pause' : 'play_arrow' }}</span>
        </button>
        <button type="button" class="flex-grow min-w-0 text-left py-1" @click="open(voice)">
          <span class="block text-base leading-5 truncate">{{ voice.name }}</span>
          <span class="block text-fg/80 text-xs">{{ voice.details }}</span>
        </button>
        <span v-if="voice.rated && !voice.text" class="flex items-center text-sm tabular-nums px-1" role="img" :aria-label="voice.label">
          <span class="material-symbols fill text-base text-fg/70" aria-hidden="true">mic</span>
          <span class="material-symbols fill text-base" :class="voice.rating ? 'text-yellow-400' : 'text-fg/30'" aria-hidden="true">star</span>
          {{ voice.rating ? $freeLibrary.number(voice.rating.average) : '–' }}
        </span>
        <button v-if="pins" type="button" class="w-11 h-11 -mr-2 shrink-0 flex items-center justify-center" :class="voice.main[0] ? 'text-yellow-400' : 'text-fg/70'" :aria-label="$strings.FreeLibraryMakeMain" :aria-pressed="voice.main[0] ? 'true' : 'false'" @click="$emit('pin', voice)">
          <span class="material-symbols text-xl" :class="voice.main[0] ? 'fill' : ''" aria-hidden="true">keep</span>
        </button>
      </li>
    </ul>
  </div>
</template>

<script>
/** Other recordings of the same book: play, open, or make one the main one. */
export default {
  props: {
    voices: { type: Array, default: () => [] },
    cards: { type: Object, default: () => ({}) },
    pins: Boolean
  },
  computed: {
    list() {
      return this.voices.map((voice) => {
        const name = voice.text ? this.$strings.FreeLibraryText : voice.narrators.join(', ') || this.$strings.FreeLibraryUnknownNarrator
        return {
          ...voice,
          name,
          away: this.cards[voice.item]?.audio === false,
          details: [voice.lang, voice.seconds && this.$elapsedPretty(voice.seconds)].filter(Boolean).join(', '),
          label: voice.rating ? this.$getString('FreeLibraryNarratorRating', [this.$freeLibrary.number(voice.rating.average), voice.rating.votes]) : this.$strings.FreeLibraryNotRated
        }
      })
    }
  },
  methods: {
    isPlaying(voice) {
      return this.$store.state.playerIsPlaying && this.$store.getters['getIsMediaStreaming'](voice.item)
    },
    open(voice) {
      this.$router.push(`/item/${voice.item}`)
    }
  }
}
</script>
