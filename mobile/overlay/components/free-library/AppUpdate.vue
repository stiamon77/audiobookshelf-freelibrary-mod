<template>
  <section class="mb-10">
    <p class="text-xs font-semibold text-fg-muted mb-2">Free Library for Audiobookshelf</p>
    <p v-if="module" class="text-sm pb-3" :class="$freeLibrary.state.module === 'old_module' ? 'font-semibold' : 'text-fg/80'">{{ module }}</p>
    <template v-if="status">
    <p>{{ $getString('FreeLibraryAppVersion', [status.version]) }}</p>
    <p role="status" class="text-sm pt-1" :class="status.error || status.latest ? 'font-semibold' : 'text-fg/80'">{{ text }}</p>
    <p v-if="notes" class="text-sm pt-2 whitespace-pre-line">{{ notes }}</p>

    <div v-if="percent !== null" role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="percent" class="h-1.5 rounded-full bg-fg/20 overflow-hidden mt-3"><div class="h-full bg-success" :style="{ width: percent + '%' }" /></div>
    <p v-if="!status.allowed" class="text-sm pt-3">{{ $strings.FreeLibraryUpdateAllowHelp }}</p>
    <div class="flex flex-wrap pt-3" style="gap: 8px">
      <ui-btn v-if="status.latest" color="success" :padding-x="4" :loading="!!busy" @click="install">{{ $getString('FreeLibraryUpdateInstall', [status.latest]) }}</ui-btn>
      <ui-btn v-else-if="!status.allowed" :padding-x="4" @click="$freeLibrary.updater.allow()">{{ $strings.FreeLibraryUpdateAllow }}</ui-btn>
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
import freeLibraryUpdate from '@/mixins/freeLibraryUpdate'

/** In the settings: the version of this app, "Check for an update" and the switch of automatic updates. */
export default {
  mixins: [freeLibraryUpdate],
  computed: {
    /** Does the server have the module, and is it new enough? */
    module() {
      if (!this.$store.state.user.user) return ''
      return { ok: this.$strings.FreeLibraryModuleOk, old_module: this.$strings.FreeLibraryModuleOld, no_module: this.$strings.FreeLibraryModuleNone }[this.$freeLibrary.state.module] || ''
    },
    text() {
      if (this.work) return this.work
      if (this.status.latest) return this.$getString('FreeLibraryUpdateFound', [this.status.latest])
      if (!this.status.checked) return ''
      return `${this.$strings.FreeLibraryUpdateNone} ${this.$getString('FreeLibraryUpdateChecked', [this.$formatDate(this.status.checked, this.$languageCodes.current === 'ru' ? 'dd.MM.yyyy HH:mm' : 'MMM d, yyyy HH:mm')])}`
    },
    /** What is new in the version that waits; otherwise in this one, if it came as an update */
    notes() {
      return this.words(this.status.latest ? this.status.notes : this.status.news)
    }
  },
  methods: {
    check() {
      return this.run('check', () => this.$freeLibrary.updater.check())
    },
    toggle() {
      return this.run('auto', () => this.$freeLibrary.updater.setAuto({ on: !this.status.auto }))
    }
  },
  mounted() {
    this.$freeLibrary.library()
    this.$freeLibrary.updateStatus()
  }
}
</script>
