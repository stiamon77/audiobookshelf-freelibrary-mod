const POLL_MS = 4000

/** What the Free Library module adds to the page of a book. Without the module on the server everything here stays empty. */
export default {
  data() {
    return {
      fl: null, // the module's answer about this book
      flLibrary: null,
      flVoices: [],
      flCards: {},
      flSimilar: [],
      flBusy: false,
      flTimer: null,
      flReading: false, // "Read" was pressed: the text opens as soon as it is on the server
      flLost: false, // the last question about the book got no answer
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
    /** Only silence is there: nothing to save on the phone */
    flStub() {
      return !!this.fl && !['audio', 'own', 'text'].includes(this.fl.state)
    },
    /** The same of a book that is only a text */
    flNothingToSave() {
      return this.flStub || (this.fl?.state === 'text' && this.fl.text?.state !== 'here')
    },
    /** "Listen" was pressed: the book starts as soon as its files are on the server */
    flStarts() {
      return !!this.serverLibraryItemId && this.$freeLibrary.state.waiting === this.serverLibraryItemId
    },
    /** For the headphones on the cover */
    flSound() {
      return !this.fl || !this.numTracks || this.fl.state === 'text' ? null : this.flStub ? 'away' : 'here'
    },
    /** The big button "Listen"; null: the book is only a text */
    flListen() {
      const { $strings, $getString, $freeLibrary, fl } = this
      if (!fl || fl.state === 'text' || !this.numTracks) return null
      const tile = { icon: 'play_arrow', title: $strings.FreeLibraryListen, details: '', progress: 0, loading: -1, busy: false, disabled: false }
      const length = this.$elapsedPretty(this.duration)
      if (this.flStub && !this.hasLocal) {
        if (fl.state === 'stub') return { ...tile, icon: 'cloud_download', details: `${fl.wish && fl.wish_at ? $strings.FreeLibraryAtNight : $strings.FreeLibraryToLoad} · ${$freeLibrary.size(fl.size)}`, disabled: this.flBusy || !fl.can_download }
        const { done, total } = fl.current || {}
        const percent = total ? Math.min(99, Math.floor((100 * done) / total)) : 0
        const wait = fl.state === 'queued' || !total
        return {
          ...tile,
          icon: fl.can_cancel ? 'close' : 'cloud_download',
          title: wait ? $strings.FreeLibraryCardQueued : $getString('FreeLibraryLoadingShort', [percent]),
          details: fl.paused && wait ? $strings.FreeLibraryPaused : this.flStarts ? $strings.FreeLibraryStartsItself : wait ? `${length} · ${$freeLibrary.size(fl.size)}` : $getString('FreeLibraryLoadingOf', [$freeLibrary.size(done), $freeLibrary.size(total)]),
          label: fl.can_cancel ? `${$strings.FreeLibraryCancelShort}. ${$getString('FreeLibraryLoadingShort', [percent])}` : null,
          loading: percent,
          disabled: this.flBusy || !fl.can_cancel
        }
      }
      const progress = this.userItemProgress?.progress || 0
      return {
        ...tile,
        icon: this.playerIsPlaying ? 'pause' : 'play_arrow',
        title: this.playerIsPlaying ? $strings.ButtonPause : $strings.FreeLibraryListen,
        details: this.userIsFinished ? $strings.FreeLibraryListened : progress > 0 ? $getString('FreeLibraryLeft', [this.$elapsedPretty(this.userTimeRemaining)]) : length,
        progress: this.userIsFinished ? 1 : progress,
        busy: this.playerIsStartingForThisMedia
      }
    },
    /** The card where the reading goes on: every recording has the same text, but the place is kept with one card */
    flReadCard() {
      const cards = this.fl?.text?.cards || []
      const place = ({ item }) => {
        const progress = this.$store.getters['user/getUserMediaProgress'](item)
        return progress?.ebookProgress > 0 ? { item, progress: progress.ebookProgress, at: progress.lastUpdate || 0 } : null
      }
      const begun = cards
        .map(place)
        .filter(Boolean)
        .sort((a, b) => b.at - a.at)[0]
      const item = begun?.item || this.serverLibraryItemId
      return { item, progress: begun?.progress || 0, state: cards.find((card) => card.item === item)?.state || this.fl?.text?.state }
    },
    /** 'here': can be read at once, 'away', 'queued', 'loading'; null: there is no text */
    flTextState() {
      if (this.localLibraryItem?.media?.ebookFile) return 'here'
      if (this.fl?.text) return this.flReadCard.state
      return this.ebookFile ? 'here' : null
    },
    /** The big button "Read"; null: there is no text */
    flRead() {
      const { $strings, $getString, $freeLibrary } = this
      if (!this.fl || !this.flTextState) return null
      const text = this.fl.text
      const own = this.userItemProgress?.ebookProgress || 0
      const progress = Math.min(1, text ? this.flReadCard.progress || own : own)
      const size = text?.size ? $freeLibrary.size(text.size) : ''
      const length = text?.pages ? $getString('FreeLibraryPages', [text.pages]) : size
      const tile = { icon: 'menu_book', title: $strings.FreeLibraryRead, details: length || (this.ebookFormat || '').toUpperCase(), progress, loading: -1, busy: false, disabled: false }
      if (this.flTextState === 'here') return { ...tile, ...(progress > 0 && { details: progress > 0.995 ? $strings.FreeLibraryReadDone : $getString('FreeLibraryReadPart', [Math.max(1, Math.round(100 * progress))]) }) }
      if (this.flTextState === 'away') return { ...tile, icon: 'cloud_download', details: [$strings.FreeLibraryToLoad, size].filter(Boolean).join(' · '), disabled: this.flBusy || !text.can_load }
      return { ...tile, icon: 'close', title: this.flTextState === 'queued' ? $strings.FreeLibraryCardQueued : $getString('FreeLibraryLoadingShort', [text.percent]), details: this.fl.paused ? $strings.FreeLibraryPaused : this.flReading ? $strings.FreeLibraryOpensItself : '', label: $strings.FreeLibraryCancelShort, loading: text.percent, disabled: this.flBusy }
    },
    flNote() {
      if (this.fl?.text?.error && this.flTextState === 'away') return this.fl.text.error === 'low_space' ? this.$strings.FreeLibraryNoRoomNote : this.$strings.FreeLibraryTextFailed
      if (!this.fl || this.hasLocal) return ''
      if (this.fl.paused && this.fl.state === 'queued') return this.$strings.FreeLibraryPausedNote
      if (this.flStarts) return this.$strings.FreeLibraryStartsToast
      if (this.fl.state === 'loading') return this.$strings.FreeLibraryLoadingNote
      if (this.fl.state === 'queued') return this.$getString('FreeLibraryQueuedNote', [this.fl.place])
      if (this.fl.state !== 'stub') return ''
      if (this.fl.error === 'low_space') return this.$strings.FreeLibraryNoRoomNote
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
      if ((!this.fl && !this.flLost) || this._isDestroyed) return // the page may be closed already: nobody would stop the timer
      if (this.fl) this.flLoadVoices()
      if (this.fl) this.flSimilar = await this.$freeLibrary.similar(id)
      if (this._isDestroyed) return
      if (!this.flTimer) this.flTimer = setInterval(() => !document.hidden && (this.flStub || this.flLost) && !this.flBusy && this.flRefresh(), POLL_MS)
    },
    async flRefresh() {
      const wasAway = this.flStub
      const before = this.fl
      let lost = false
      this.fl = await this.$freeLibrary.item(this.serverLibraryItemId).catch(() => {
        lost = true
        return this.fl
      })
      this.flLost = lost
      if (this._isDestroyed) return
      if (!before && this.fl && this.flTimer) this.flLoadVoices() // the connection is back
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
    async flWishPress() {
      await this.flRun(() => this.$freeLibrary.setWish(this.serverLibraryItemId, !this.fl.wish))
      this.flRefresh()
    },
    flListenPress() {
      if (!this.flStub || this.hasLocal) return this.playClick()
      return this.fl.state === 'stub' ? this.flDownload() : this.flCancel()
    },
    async flReadPress() {
      if (this.flTextState === 'here') return this.flOpenText()
      await this.$hapticsImpact()
      const load = this.flTextState === 'away'
      const { item } = this.flReadCard
      this.flReading = load
      if (!(await this.flRun(() => this.$freeLibrary.text(item, load ? 'load' : 'cancel')))) this.flReading = false
      await this.flRefresh()
      while (this.flReading && !this._isDestroyed && ['queued', 'loading'].includes(this.flTextState)) {
        await new Promise((resolve) => setTimeout(resolve, 1000))
        await this.flRefresh()
      }
      const open = this.flReading && !this._isDestroyed && this.flTextState === 'here'
      this.flReading = false
      if (open) this.flOpenText()
    },
    async flOpenText() {
      const { item } = this.flReadCard
      if (this.localLibraryItem?.media?.ebookFile || !this.fl?.text) return this.readBook()
      const book = await this.flRun(() => this.$nativeHttp.get(`/api/items/${item}?expanded=1`))
      if (!book || this._isDestroyed) return
      if (item === this.serverLibraryItemId && !this.isLocal) this.libraryItem = book
      this.$store.commit('showReader', { libraryItem: book, keepProgress: true })
    },
    async flDownload() {
      await this.$hapticsImpact()
      const book = { libraryItemId: this.serverLibraryItemId, serverLibraryItemId: this.serverLibraryItemId }
      const asked = await this.flRun(() => this.$freeLibrary.download(book.libraryItemId))
      const waits = asked && (await this.$freeLibrary.holdPlay(book, true))
      await this.flRefresh()
      if (asked && !waits && this.fl?.state === 'audio' && !this._isDestroyed) this.$eventBus.$emit('play-item', book) // a small book is here at once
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
