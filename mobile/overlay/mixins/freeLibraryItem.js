const POLL_MS = 4000

/** What the Free Library module adds to the page of a book. Without the module on the server everything here stays empty. */
export default {
  data() {
    return {
      fl: null, // the module's answer about this book
      flLibrary: null,
      flVoices: [],
      flCards: {},
      flBusy: false,
      flTimer: null,
      showRatings: false,
      showStops: false
    }
  },
  watch: {
    'libraryItem.id': {
      immediate: true,
      handler(id) {
        if (id) this.flLoad()
      }
    }
  },
  computed: {
    /** The files are not on the server yet: instead of "Play" the book can be asked for. */
    flAway() {
      if (!this.fl || this.hasLocal) return false
      return ['queued', 'loading'].includes(this.fl.state) || (this.fl.state === 'stub' && this.fl.can_download)
    },
    /** Only silence is there: nothing to save on the phone */
    flStub() {
      return !!this.fl && !['audio', 'own'].includes(this.fl.state)
    },
    flNote() {
      if (!this.fl || this.hasLocal) return ''
      if (this.fl.state === 'loading') return this.$strings.FreeLibraryLoadingNote
      if (this.fl.state === 'queued') return this.$getString('FreeLibraryQueuedNote', [this.fl.place])
      if (this.fl.state !== 'stub') return ''
      return this.fl.error ? this.$strings.FreeLibraryFailedNote : this.fl.can_download ? '' : this.$strings.FreeLibraryAwayNote
    },
    flOthers() {
      return this.flVoices.filter((voice) => voice.item !== this.serverLibraryItemId)
    },
    /** The ways from the outermost series to the one the book stands in */
    flSeries() {
      return (this.fl?.series || []).map((way) => ({
        num: way.num,
        steps: way.names.map((name) => ({ name, id: this.series.find((series) => series.name === name)?.id }))
      }))
    }
  },
  methods: {
    async flLoad() {
      const id = this.serverLibraryItemId
      if (!id || this.isPodcast) return
      this.flLibrary = await this.$freeLibrary.library()
      if (!this.flLibrary) return
      await this.flRefresh()
      if (!this.fl || this._isDestroyed) return // the page may be closed already: nobody would stop the timer
      this.flLoadVoices()
      if (!this.flTimer) this.flTimer = setInterval(() => !document.hidden && this.flStub && !this.flBusy && this.flRefresh(), POLL_MS)
    },
    async flRefresh() {
      const wasAway = this.flStub
      this.fl = await this.$freeLibrary.item(this.serverLibraryItemId).catch(() => this.fl)
      if (this._isDestroyed) return
      if (wasAway && this.fl?.state === 'audio' && !this.isLocal) this.loadServerLibraryItem() // real tracks instead of silence
    },
    async flLoadVoices() {
      const voices = await this.$freeLibrary.voices(this.serverLibraryItemId).catch(() => [])
      if (voices.length > 1) this.flCards = await this.$freeLibrary.cards(voices.map((voice) => voice.item)).catch(() => ({}))
      this.flVoices = voices
    },
    /** command: a promise of the module; its failure is told, the page then shows what is really there */
    async flRun(command) {
      this.flBusy = true
      try {
        return await command()
      } catch (error) {
        console.error('[freeLibrary]', error)
        this.$toast.error(this.$strings.FreeLibraryFailed)
      } finally {
        this.flBusy = false
      }
    },
    async flDownload() {
      await this.$hapticsImpact()
      await this.flRun(() => this.$freeLibrary.download(this.serverLibraryItemId))
      this.flRefresh()
    },
    async flCancel() {
      await this.$hapticsImpact()
      await this.flRun(() => this.$freeLibrary.cancel(this.serverLibraryItemId))
      this.flRefresh()
    },
    async flRate({ kind, value }) {
      const info = await this.flRun(() => this.$freeLibrary.rate(this.serverLibraryItemId, kind, value))
      if (!info) return
      this.fl = info
      this.flLoadVoices()
    },
    async flPlay(voice) {
      await this.$hapticsImpact()
      if (this.$store.state.playerIsPlaying && this.$store.getters['getIsMediaStreaming'](voice.item)) return this.$eventBus.$emit('pause-item')
      if (this.playerIsStartingPlayback) return
      this.$store.commit('setPlayerIsStartingPlayback', voice.item)
      this.$eventBus.$emit('play-item', { libraryItemId: voice.item, serverLibraryItemId: voice.item })
    },
    async flPin(voice) {
      if (await this.flRun(() => this.$freeLibrary.setMain(voice.item, !voice.main[0]))) this.flLoadVoices()
    },
    async flHide(kinds) {
      const hidden = await this.flRun(() => this.$freeLibrary.hide(this.serverLibraryItemId, kinds))
      if (!hidden) return
      this.showStops = false
      this.$toast.success(this.$strings.FreeLibraryHidden)
      this.$router.replace('/bookshelf')
    }
  },
  beforeDestroy() {
    clearInterval(this.flTimer)
  }
}
