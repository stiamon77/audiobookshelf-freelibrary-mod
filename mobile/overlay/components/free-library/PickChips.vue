<template>
  <ul v-if="chips.length" :aria-label="$strings.FreeLibraryPick" class="w-full flex items-center overflow-x-auto px-2 bg-bg relative z-10" style="height: 56px; gap: 8px">
    <li v-for="chip in chips" :key="chip.key" class="shrink-0">
      <button type="button" :aria-label="$getString('FreeLibraryPickRemove', [chip.text])" class="flex items-center rounded-full border border-warning pl-3 pr-2 text-sm whitespace-nowrap" style="height: 44px; background: rgba(251, 140, 0, 0.18)" @click="$freeLibrary.setPick(libraryId, chip.less)">
        {{ chip.text }}
        <span class="material-symbols text-lg pl-1" aria-hidden="true">close</span>
      </button>
    </li>
    <li class="shrink-0">
      <button type="button" class="text-sm underline text-fg/80 px-2 whitespace-nowrap" style="height: 44px" @click="$freeLibrary.setPick(libraryId, null)">{{ $strings.FreeLibraryPickResetAll }}</button>
    </li>
  </ul>
</template>

<script>
/** Above the shelf: what it is narrowed by, each with a way to take it back */
export default {
  computed: {
    libraryId() {
      return this.$store.state.libraries.currentLibraryId
    },
    chips() {
      return this.$freeLibrary.pickChips(this.libraryId)
    }
  }
}
</script>
