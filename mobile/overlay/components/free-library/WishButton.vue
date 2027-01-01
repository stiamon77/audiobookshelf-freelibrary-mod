<template>
  <button type="button" class="btn relative outline-none rounded-md shadow-md border flex items-center px-3 mx-1 mr-auto bg-primary font-semibold" :class="wished ? 'border-yellow-400 text-yellow-400' : 'border-border'" style="min-height: 44px; gap: 8px" :disabled="busy" :aria-label="wished ? `${$strings.FreeLibraryWished}. ${$strings.FreeLibraryWishRemove}` : null" @click="$emit('press')">
    <span class="material-symbols text-2xl" aria-hidden="true">{{ wished ? 'playlist_add_check' : 'playlist_add' }}</span>
    {{ wished ? $strings.FreeLibraryWished : $strings.FreeLibraryWish }}
  </button>
</template>

<script>
/** Puts the book on the list "Want to listen" and takes it off. */
export default {
  props: {
    wished: Boolean,
    busy: Boolean
  }
}
</script>
