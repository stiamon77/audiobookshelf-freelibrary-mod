<template>
  <section class="mb-10">
    <p class="text-xs font-semibold text-fg-muted mb-2">Free Library for Audiobookshelf</p>
    <p v-if="module" class="text-sm pb-3" :class="$freeLibrary.state.module === 'old_module' ? 'font-semibold' : 'text-fg/80'">{{ module }}</p>
    <template v-if="status">
    <p>{{ $getString('FreeLibraryAppVersion', [status.version]) }}</p>
    <p role="status" class="text-sm pt-1" :class="status.error || status.latest ? 'font-semibold' : 'text-fg/80'">{{ text }}</p>
    <p v-if="status.latest && notes" class="text-sm pt-2 whitespace-pre-line">{{ notes }}</p>

    <div v-if="percent !== null" role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="percent" class="h-1.5 rounded-full bg-fg/20 overflow-hidden mt-3"><div class="h-full bg-success" :style="{ width: percent + '%' }" /></div>
    <p v-if="status.latest && !status.allowed" class="text-sm pt-3">{{ $strings.FreeLibraryUpdateAllowHelp }}</p>
    <div class="flex flex-wrap pt-3" style="gap: 8px">
      <ui-btn v-if="status.latest && !status.allowed" color="success" :padding-x="4" @click="allow">{{ $strings.FreeLibraryUpdateAllow }}</ui-btn>
      <ui-btn v-else-if="status.latest" color="success" :padding-x="4" :loading="!!busy" @click="install">{{ $getString('FreeLibraryUpdateInstall', [status.latest]) }}</ui-btn>
      <ui-btn :padding-x="4" :loading="busy === 'check'" :disabled="!!busy" @click="check">{{ $strings.FreeLibraryUpdateCheck }}</ui-btn>
    </div>

    <button type="button" role="switch" :aria-checked="status.auto ? 'true' : 'false'" class="w-full flex items-center text-left pt-5 pb-2" @click="toggle">
      <span class="w-10 shrink-0 flex justify-center"><ui-toggle-switch :value="status.auto" class="pointer-events-none" /></span>
      <span class="pl-4"><span class="block">{{ $strings.FreeLibraryUpdateAuto }}</span><span class="block text-sm text-fg/80">{{ status.quiet ? $strings.FreeLibraryUpdateAutoHelp : $strings.FreeLibraryUpdateAutoOld }}</span></span>
    </button>
    </template>
  </section>
</template>

<script>
/** In the settings: the version of this app, "Check for an update" and the switch of automatic updates. */
export default {
  data() {
    return { busy: null, listener: null }
  },
  computed: {
    status() {
      return this.$freeLibrary.state.update
    },
    /** Does the server have the module, and is it new enough? */
    module() {
      if (!this.$store.state.user.user) return ''
      return { ok: this.$strings.FreeLibraryModuleOk, old_module: this.$strings.FreeLibraryModuleOld, no_module: this.$strings.FreeLibraryModuleNone }[this.$freeLibrary.state.module] || ''
    },
    percent() {
      return this.busy === 'install' && this.status.progress >= 0 && this.status.progress < 100 ? this.status.progress : null
    },
    text() {
      if (this.busy === 'check') return this.$strings.FreeLibraryUpdateChecking
      if (this.percent !== null) return this.$getString('FreeLibraryUpdateLoading', [this.percent])
      if (this.busy === 'install') return this.$strings.FreeLibraryUpdateInstalling
      if (this.status.error) return this.$strings[`FreeLibraryUpdateError_${this.status.error}`] || this.$strings.FreeLibraryFailed
      if (this.status.latest) return this.$getString('FreeLibraryUpdateFound', [this.status.latest])
      if (!this.status.checked) return ''
      return `${this.$strings.FreeLibraryUpdateNone} ${this.$getString('FreeLibraryUpdateChecked', [this.$formatDate(this.status.checked, this.$languageCodes.current === 'ru' ? 'dd.MM.yyyy HH:mm' : 'MMM d, yyyy HH:mm')])}`
    },
    /** English above the line, Russian under it; how to install, under the heading, is not for here */
    notes() {
      const parts = (this.status.notes || '').split(/\r?\n---\r?\n/)
      const text = (this.$languageCodes.current === 'ru' && parts[1]) || parts[0]
      return text.split(/^## /m)[0].replace(/\*\*|`/g, '').trim()
    }
  },
  methods: {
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
    check() {
      return this.run('check', () => this.$freeLibrary.updater.check())
    },
    async install() {
      if (this.busy) return
      await this.run('install', () => this.$freeLibrary.updater.install())
      if (!this.status.latest || this.status.error) return
      this.busy = 'install' // Android works on it now; it closes the app, asks, or refuses
      this.timer = setTimeout(this.answered, 20000)
    },
    answered() {
      clearTimeout(this.timer)
      this.timer = null
      this.busy = null
    },
    allow() {
      return this.$freeLibrary.updater.allow()
    },
    toggle() {
      return this.run('auto', () => this.$freeLibrary.updater.setAuto({ on: !this.status.auto }))
    },
    /** Back from the page of Android where installing is allowed */
    shown() {
      if (!document.hidden && !this.busy) this.$freeLibrary.updateStatus()
    }
  },
  async mounted() {
    this.$freeLibrary.library()
    await this.$freeLibrary.updateStatus()
    document.addEventListener('visibilitychange', this.shown)
    if (this.status) this.listener = await this.$freeLibrary.updater.addListener('update', (status) => {
        this.$freeLibrary.state.update = status
        if (this.timer) this.answered()
      })
    if (this._isDestroyed) this.listener?.remove?.()
  },
  beforeDestroy() {
    clearTimeout(this.timer)
    document.removeEventListener('visibilitychange', this.shown)
    this.listener?.remove?.()
  }
}
</script>
