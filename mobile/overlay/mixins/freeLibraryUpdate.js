/** An update of this app: what is known about it and how to install it. For the settings and for the window. */
export default {
  data() {
    return { busy: null, waits: false }
  },
  computed: {
    status() {
      return this.$freeLibrary.state.update
    },
    percent() {
      return this.busy === 'install' && this.status.progress >= 0 && this.status.progress < 100 ? this.status.progress : null
    },
    /** What happens now, or what went wrong */
    work() {
      if (this.busy === 'check') return this.$strings.FreeLibraryUpdateChecking
      if (this.percent !== null) return this.$getString('FreeLibraryUpdateLoading', [this.percent])
      if (this.busy === 'install') return this.$strings.FreeLibraryUpdateInstalling
      if (this.status.error) return this.$strings[`FreeLibraryUpdateError_${this.status.error}`] || this.$strings.FreeLibraryFailed
      return ''
    }
  },
  methods: {
    /** English above the line, Russian under it; how to install, under the heading, is not for here */
    words(notes) {
      const parts = (notes || '').split(/\r?\n---\r?\n/)
      const text = (this.$languageCodes.current === 'ru' && parts[1]) || parts[0]
      return text.split(/^## /m)[0].replace(/\*\*|`/g, '').trim()
    },
    async run(name, command) {
      if (this.busy) return
      this.busy = name
      try {
        await this.$hapticsImpact()
        this.$freeLibrary.state.update = await command()
      } catch (error) {
        console.error('[freeLibrary] update', error)
        this.$toast.error(this.$strings.FreeLibraryFailed)
      } finally {
        this.busy = null
      }
    },
    async install() {
      if (this.busy) return
      if (!this.status.allowed) {
        this.waits = true // for the person to come back from the page of Android
        return this.$freeLibrary.updater.allow()
      }
      await this.run('install', () => this.$freeLibrary.updater.install())
      if (!this.status.latest || this.status.error) return
      this.busy = 'install' // Android works on it now; it closes the app, asks, or refuses
      this.timer = setTimeout(this.answered, 20000)
    },
    answered() {
      if (!this.timer) return
      clearTimeout(this.timer)
      this.timer = null
      this.busy = null
    },
    async back() {
      if (document.hidden || this.busy || !this.status) return
      const waits = this.waits
      this.waits = false
      const status = await this.$freeLibrary.updateStatus()
      if (waits && status?.allowed && status.latest) this.install()
    }
  },
  mounted() {
    this.$eventBus.$on('free-library-update', this.answered)
    document.addEventListener('visibilitychange', this.back)
  },
  beforeDestroy() {
    clearTimeout(this.timer)
    this.$eventBus.$off('free-library-update', this.answered)
    document.removeEventListener('visibilitychange', this.back)
  }
}
