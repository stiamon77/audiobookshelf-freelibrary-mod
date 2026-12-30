<template>
  <modals-modal v-model="show" :width="360" height="100%">
    <div class="w-full h-full overflow-hidden absolute top-0 left-0 flex items-center justify-center" @click="show = false">
      <div v-if="status && status.latest" role="dialog" :aria-label="title" class="w-full overflow-x-hidden overflow-y-auto bg-primary rounded-xl border border-fg/20 p-5" style="max-height: 80%" @click.stop>
        <div class="flex items-center">
          <img src="/Logo.png" alt="" class="h-10 w-10 shrink-0 mr-3 rounded-md" style="background: #232323" />
          <div>
            <p class="text-lg font-semibold leading-6">{{ title }}</p>
            <p class="text-xs text-fg/80">{{ $getString('FreeLibraryUpdateNow', [status.version]) }}</p>
          </div>
        </div>
        <p v-if="notes" class="text-sm leading-6 pt-4 whitespace-pre-line">{{ notes }}</p>
        <p v-if="!status.allowed" class="text-sm text-fg/80 pt-3">{{ $strings.FreeLibraryUpdateAllowHelp }}</p>
        <p v-if="work" role="status" class="text-sm font-semibold pt-3">{{ work }}</p>
        <div v-if="percent !== null" role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="percent" class="h-1.5 rounded-full bg-fg/20 overflow-hidden mt-3"><div class="h-full bg-success" :style="{ width: percent + '%' }" /></div>
        <div class="flex justify-end pt-5" style="gap: 8px">
          <ui-btn :padding-x="4" @click="show = false">{{ $strings.FreeLibraryUpdateLater }}</ui-btn>
          <ui-btn color="success" :padding-x="4" :loading="!!busy" @click="install">{{ $strings.FreeLibraryUpdateDo }}</ui-btn>
        </div>
      </div>
    </div>
  </modals-modal>
</template>

<script>
import freeLibraryUpdate from '@/mixins/freeLibraryUpdate'

const LATER = 'freeLibraryUpdateLater'
const DAY_MS = 24 * 3600 * 1000

/** "Version ... is out": when the app is open, nothing plays and nobody has said "later" within a day. */
export default {
  mixins: [freeLibraryUpdate],
  data() {
    return { opened: false }
  },
  computed: {
    show: {
      get() {
        return this.opened
      },
      set(value) {
        if (!value && this.opened && this.status?.latest) localStorage.setItem(LATER, JSON.stringify({ version: this.status.latest, at: Date.now() }))
        this.opened = value
      }
    },
    title() {
      return this.$getString('FreeLibraryUpdateOut', [this.status.latest])
    },
    notes() {
      return this.words(this.status.notes)
    },
    /** Is it a good moment? The settings show the same, and a window over a book that plays is in the way. */
    good() {
      return this.$freeLibrary.state.updateShown && !!this.status?.latest && !this.$store.state.playerIsPlaying && !this.$store.state.globals.isModalOpen && this.$route.path !== '/settings'
    }
  },
  watch: {
    good: { immediate: true, handler: 'offer' },
    'status.latest'(latest) {
      if (!latest) this.opened = false
    },
    '$route.path'(path) {
      if (path === '/settings') this.opened = false
    }
  },
  methods: {
    offer() {
      if (!this.good || this.opened) return
      let later = null
      try {
        later = JSON.parse(localStorage.getItem(LATER))
      } catch (error) {} // nothing readable: as if nobody had said "later"
      if (later?.version === this.status.latest && Date.now() - later.at < DAY_MS) return
      this.opened = true
    },
    shown() {
      if (!document.hidden) this.offer() // a day after "later" the app may still be open
    },
    /** From the notification: the person has asked for it */
    force() {
      localStorage.removeItem(LATER)
      this.offer()
    }
  },
  mounted() {
    this.$eventBus.$on('free-library-update-window', this.force)
    document.addEventListener('visibilitychange', this.shown)
  },
  beforeDestroy() {
    this.$eventBus.$off('free-library-update-window', this.force)
    document.removeEventListener('visibilitychange', this.shown)
  }
}
</script>
