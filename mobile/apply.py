#!/usr/bin/env python3
"""Turn a checkout of the official audiobookshelf-app (the tag in SOURCE) into Free Library for Audiobookshelf.

  python3 mobile/apply.py CHECKOUT

Stops with an error if the app changed so much that a place to insert was not found."""
import json
import pathlib
import shutil
import sys

here, app = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
VERSION = (here / 'VERSION').read_text().strip()
REPO = 'https://github.com/stiamon77/audiobookshelf-freelibrary-mod'
APP_ID = 'io.github.stiamon77.freelibrary'

if (app / 'plugins/freeLibrary.js').exists():
    sys.exit('Already applied. Take a clean checkout.')
shutil.copytree(here / 'overlay', app, dirs_exist_ok=True)


def change(file, *changes):
    """changes: (text, its replacement[, how many times it occurs])"""
    path = app / file
    text = path.read_text(encoding='utf-8')
    for old, new, *times in changes:
        if text.count(old) != (times[0] if times else 1):
            sys.exit(f'{file} changed, not found: {old.strip()}')
        text = text.replace(old, new)
    path.write_text(text, encoding='utf-8')


# ---------- texts ----------
for file in (here / 'strings').glob('*.json'):
    path = app / 'strings' / file.name
    path.write_text(json.dumps(json.loads(path.read_text(encoding='utf-8')) | json.loads(file.read_text(encoding='utf-8')), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

change('nuxt.config.js',
       ("'@/plugins/i18n.js']", "'@/plugins/i18n.js', '@/plugins/freeLibrary.js']"),
       ("'https://play.google.com/store/apps/details?id=com.audiobookshelf.app'", f"'{REPO}/releases'"),
       ('    version: pkg.version', f"    version: pkg.version,\n    freeLibraryVersion: '{VERSION}'"))

# ---------- the page of a book ----------
BUTTON = 'class="flex items-center justify-center mx-1" :padding-x="2"'
change('pages/item/_id/index.vue',
       ('        <!-- tables -->\n', '        <free-library-similar v-if="fl" :items="flSimilar" />\n\n        <!-- tables -->\n'),
       ('        <div v-if="!isPodcast" class="absolute bottom-0 left-0 h-1 z-10', '        <free-library-cover-badge v-if="fl" :sound="flSound" :text="flTextState" :voices="flVoices.filter((voice) => !voice.text).length" />\n        <div v-if="!isPodcast" class="absolute bottom-0 left-0 h-1 z-10'),
       ('          <div v-if="showPlay || showRead" class="flex mt-4 -mx-1">',
        '          <div v-if="fl && (showPlay || showRead)" class="flex mt-4" style="gap: 8px">\n'
        '            <free-library-tile v-if="flListen" :tile="flListen" color="#2e7d32" @press="flListenPress" />\n'
        '            <free-library-tile v-if="flRead" :tile="flRead" color="#1565c0" @press="flReadPress" />\n          </div>\n'
        '          <div v-if="showPlay || showRead" class="flex -mx-1" :class="fl ? \'mt-2 justify-end\' : \'mt-4\'">'),
       ('            <ui-btn v-if="showPlay" color="success"', '            <ui-btn v-if="showPlay && !fl" color="success"'),
       ('            <ui-btn v-if="showRead" color="info"', '            <ui-btn v-if="showRead && !fl" color="info"'),
       ('            <ui-btn color="primary" ' + BUTTON + ' @click="moreButtonPress">',
        '            <free-library-wish-button v-if="fl && fl.wish !== undefined && fl.state !== \'text\'" :wished="fl.wish" :busy="flBusy" @press="flWishPress" />\n'
        '            <ui-btn v-if="fl && flLibrary && flLibrary.stops" color="primary" ' + BUTTON + ' :aria-label="$strings.FreeLibraryAddToStopList" @click="showStops = true">\n'
        '              <span class="material-symbols text-2xl" aria-hidden="true">visibility_off</span>\n            </ui-btn>\n'
        '            <ui-btn color="primary" ' + BUTTON + ' @click="moreButtonPress">'),
       ('          <div v-if="!isPodcast && progressPercent > 0" class="px-4 py-2',  # the big buttons tell it
        '          <p v-if="flNote" role="status" class="flex items-start text-sm pt-3 px-1"><span class="material-symbols text-lg leading-5 text-fg/70 pr-2" aria-hidden="true">info</span>{{ flNote }}</p>\n'
        '          <free-library-ratings v-if="fl" :info="fl" @open="showRatings = true" />\n\n'
        '          <div v-if="!isPodcast && !fl && progressPercent > 0" class="px-4 py-2'),
       ('          <div v-if="series?.length" class="text-sm">\n',
        '          <div v-if="series?.length && flSeries.length" class="text-sm">\n'
        '            <p v-for="(way, index) in flSeries" :key="index">\n'
        '              <template v-for="(step, at) in way.steps"><span v-if="at" :key="`${at}-to`" class="text-fg-muted"> › </span><nuxt-link v-if="step.id" :key="at" :to="`/bookshelf/series/${step.id}`" class="underline">{{ step.name }}</nuxt-link><span v-else :key="at">{{ step.name }}</span></template><span v-if="way.num"> #{{ way.num }}</span>\n'
        '            </p>\n          </div>\n'
        '          <div v-else-if="series?.length" class="text-sm">\n'),
       ('          <div v-if="genres.length" class="text-fg-muted uppercase text-sm">',
        '          <free-library-voices v-if="flOthers.length" class="col-span-full" :voices="flOthers" :cards="flCards" :pins="!!flLibrary && flLibrary.one_card" @play="flPlay" @pin="flPin" />\n\n'
        '          <div v-if="genres.length" class="text-fg-muted uppercase text-sm">'),
       ('    <modals-fullscreen-cover v-model="showFullscreenCover"',
        '    <free-library-rating-modal v-if="fl" v-model="showRatings" :info="fl" :title="title" :narrators="narrators || []" :busy="flBusy" @rate="flRate" />\n\n'
        '    <free-library-stop-modal v-if="fl" v-model="showStops" :entries="fl.hide" :busy="flBusy" @hide="flHide" />\n\n'
        '    <modals-fullscreen-cover v-model="showFullscreenCover"'),
       ("import cellularPermissionHelpers from '@/mixins/cellularPermissionHelpers'\n", "import cellularPermissionHelpers from '@/mixins/cellularPermissionHelpers'\nimport freeLibraryItem from '@/mixins/freeLibraryItem'\n"),
       ('  mixins: [cellularPermissionHelpers],', '  mixins: [cellularPermissionHelpers, freeLibraryItem],'),
       ("      return this.mediaMetadata.description || ''", "      return this.fl ? this.$freeLibrary.withoutRatings(this.mediaMetadata.description) : this.mediaMetadata.description || ''"),
       ('      if (this.isPodcast || this.hasLocal) return false\n', '      if (this.isPodcast || this.hasLocal || this.flNothingToSave) return false\n'))

# ---------- the playlist "Want to listen" ----------
change('pages/playlist/_id.vue',
       ('        <div class="my-8 max-w-2xl px-3">\n', '        <free-library-wish-panel :playlist-id="playlist.id" :library-id="playlist.libraryId" :items="playlistItems" />\n\n        <div :class="description ? \'my-8\' : \'my-4\'" class="max-w-2xl px-3">\n'))
change('components/tables/playlist/ItemTableRow.vue',
       ('<p class="text-xxs text-fg-muted">{{ itemDuration }}</p>', '<p class="text-xxs text-fg-muted">{{ itemDuration }}<free-library-wish-state v-if="!episodeId" :item-id="libraryItem.id" /></p>'))

# ---------- the reader ----------
# after a turn of the page Chromium may leave the frame unpainted, and the page looks empty; a layer of its own is always painted
reader = app / 'components/readers/EpubReader.vue'
change('components/readers/EpubReader.vue', ('<div id="viewer" class="h-full w-full"></div>', '<div id="viewer" class="h-full w-full"></div>'))
reader.write_text(reader.read_text(encoding='utf-8').rstrip() + '\n\n<style>\n#viewer iframe {\n  opacity: 0.999;\n}\n</style>\n', encoding='utf-8')

# ---------- shelves ----------
MARKS = '<free-library-card-marks v-if="libraryItemId && !recentEpisode && !isLocal" :items="collapsedSeries ? libraryItemIdsInSeries : [libraryItemId]" :library-id="libraryId" :series="!!collapsedSeries"'
change('components/bookshelf/LazyBookshelf.vue',
       # choosing books by several conditions at once
       ('      <div v-else class="py-4 capitalize">No {{ entityName }}</div>\n      <ui-btn v-if="hasFilter" @click="clearFilter">', '      <div v-else-if="flPicked" class="px-4 pb-4">\n        <p class="py-2 font-semibold">{{ $strings.FreeLibraryPickNothing }}</p>\n        <p class="text-base text-fg/80 pb-6">{{ hasFilter ? $strings.FreeLibraryPickNothingFilter : $strings.FreeLibraryPickNothingHelp }}</p>\n        <ui-btn color="success" @click="flPickReset">{{ $strings.FreeLibraryPickResetAll }}</ui-btn>\n      </div>\n      <div v-else class="py-4 capitalize">No {{ entityName }}</div>\n      <ui-btn v-if="hasFilter && !flPicked" @click="clearFilter">'),
       ("  computed: {\n", "  computed: {\n    flPicked() {\n      return this.page === 'books' && !!this.$freeLibrary.pickParam(this.currentLibraryId)\n    },\n"),
       ("  methods: {\n", "  methods: {\n    flPickReset() {\n      if (this.hasFilter) this.clearFilter()\n      this.$freeLibrary.setPick(this.currentLibraryId, null)\n    },\n"),
       ("        if (this.collapseSeries) {\n          searchParams.set('collapseseries', 1)\n        }\n", "        if (this.collapseSeries) {\n          searchParams.set('collapseseries', 1)\n        }\n        if (this.flPicked) searchParams.set('pick', this.$freeLibrary.pickParam(this.currentLibraryId))\n"),
       ("      this.$eventBus.$on('user-settings', this.settingsUpdated)\n", "      this.$eventBus.$on('user-settings', this.settingsUpdated)\n      this.$eventBus.$on('free-library-pick', this.settingsUpdated)\n"),
       ("      this.$eventBus.$off('user-settings', this.settingsUpdated)\n", "      this.$eventBus.$off('user-settings', this.settingsUpdated)\n      this.$eventBus.$off('free-library-pick', this.settingsUpdated)\n"),
       ('await this.$nativeHttp.get(`/api/libraries/${this.currentLibraryId}/${entityPath}${fullQueryString}`)', 'await this.$freeLibrary.get(`/api/libraries/${this.currentLibraryId}/${entityPath}${fullQueryString}`)'))
change('pages/bookshelf/index.vue', ('await this.$nativeHttp.get(`/api/libraries/${this.currentLibraryId}/personalized', 'await this.$freeLibrary.get(`/api/libraries/${this.currentLibraryId}/personalized'))
change('pages/bookshelf/authors.vue', ('await this.$nativeHttp\n', 'await this.$freeLibrary\n'))
change('pages/search.vue', ('await this.$nativeHttp.get(`/api/libraries/${this.currentLibraryId}/search?q=${value}`)', 'await this.$freeLibrary.get(`/api/libraries/${this.currentLibraryId}/search?q=${encodeURIComponent(value)}`)'))
# before the bar of progress, so that it lies over the line of ratings
change('components/cards/LazyBookCard.vue', ('    <!-- No progress shown for collapsed series in library -->\n', '    ' + MARKS + ' :note="_libraryItem.freeLibrary" :size="sizeMultiplier" :width="width" />\n\n    <!-- No progress shown for collapsed series in library -->\n'))
change('components/cards/LazyListBookCard.vue',
       ('        <p v-if="numEpisodesIncomplete" class="truncate', '        ' + MARKS + ' :width="width - coverWidth - 60" inline />\n\n        <p v-if="numEpisodesIncomplete" class="truncate'))
change('components/cards/LazySeriesCard.vue',
       ('    <div v-if="seriesPercentInProgress > 0"', '    <free-library-card-marks v-if="series" :items="books.map((book) => book.id)" :library-id="currentLibraryId" series :subseries="series.subseries || 0" :size="Math.min(1, sizeMultiplier)" :width="width" />\n\n    <div v-if="seriesPercentInProgress > 0"'))
change('components/cards/AuthorCard.vue',
       ('{{ numBooks }} {{ $strings.LabelBooks }}</p>\n', '{{ numBooks }} {{ $strings.LabelBooks }}</p>\n        <free-library-author-mark :name="name" :library-id="_author.libraryId || $store.state.libraries.currentLibraryId" :size="sizeMultiplier" />\n'))
change('components/modals/OrderModal.vue',
       ('      return this.bookItems\n', "      const library = this.$freeLibrary.isOurs(this.$store.state.libraries.currentLibraryId) && this.$freeLibrary.state.library\n      return library ? [...this.bookItems, ...library.sorts.map((by) => ({ text: this.$strings[`FreeLibrarySort_${by}`], value: `freeLibrary.${by}` }))] : this.bookItems\n"),
       ("if (val === 'recent' || val === 'addedAt') this.selectedDesc = true", "if (val === 'recent' || val === 'addedAt' || val.startsWith('freeLibrary.')) this.selectedDesc = true"))

# ---------- series inside series ----------
change('pages/bookshelf/series/_id.vue',
       ('  <bookshelf-lazy-bookshelf page="series-books"', '  <free-library-series-tree v-if="place" :tree="place.tree" :above="place.above" />\n  <bookshelf-lazy-bookshelf v-else page="series-books"'),
       ("    store.commit('globals/setSeries', series)\n    return {\n", "    store.commit('globals/setSeries', series)\n    return {\n      place: await app.$freeLibrary.series(series.libraryId, series.id),\n"),
       ('await this.$nativeHttp.get(`/api/libraries/${this.series.libraryId}/${entityPath}${fullQueryString}`)', 'await this.$freeLibrary.get(`/api/libraries/${this.series.libraryId}/${entityPath}${fullQueryString}`)'),
       ('        this.books = payload.total\n', '        this.books = payload.total\n        // a book that is not on the server yet is only silence\n        const cards = this.$freeLibrary.isOurs(this.series.libraryId) ? await this.$freeLibrary.cards(payload.results.map((item) => item.id)).catch(() => ({})) : {}\n'),
       ('          if (!(await this.$db.getLocalLibraryItem(', '          if (cards[payload.results[i].id]?.audio === false) continue\n          if (!(await this.$db.getLocalLibraryItem('),
       ("        alert(this.$getString('MessageSeriesAlreadyDownloaded'))\n", "        this.$toast.info(this.$freeLibrary.isOurs(this.series.libraryId) ? this.$strings.FreeLibraryNothingToSave : this.$getString('MessageSeriesAlreadyDownloaded'))\n        return\n"),
)
change('pages/bookshelf.vue',
       ('    <div id="bookshelf-wrapper" class="main-content overflow-y-auto overflow-x-hidden relative" :class="hideToolbar ? \'no-toolbar\' : \'\'">', '    <free-library-pick-chips v-if="$route.name === \'bookshelf-library\'" />\n    <div id="bookshelf-wrapper" class="main-content overflow-y-auto overflow-x-hidden relative" :class="hideToolbar ? \'no-toolbar\' : flPicked ? \'fl-picked\' : \'\'">'),
       ("  computed: {\n", "  computed: {\n    flPicked() {\n      return this.$route.name === 'bookshelf-library' && !!this.$freeLibrary.pickParam(this.$store.state.libraries.currentLibraryId)\n    },\n"),
       ('.main-content.no-toolbar {', '.main-content.fl-picked {\n  height: calc(100% - 128px);\n  max-height: calc(100% - 128px);\n  min-height: calc(100% - 128px);\n}\n.main-content.no-toolbar {'))
change('components/home/BookshelfToolbar.vue',
       ('          <div class="relative flex items-center px-2">\n            <span class="material-symbols text-2xl" @click="showFilterModal = true">', '          <button v-if="flPick" type="button" class="flex items-center h-9 px-2" :aria-label="flPickCount ? $getString(\'FreeLibraryPickChosen\', [flPickCount]) : $strings.FreeLibraryPick" @click="showPick = true">\n            <span class="material-symbols text-2xl" aria-hidden="true">tune</span>\n            <span v-if="flPickCount" class="bg-warning text-black text-xs font-bold rounded-full flex items-center justify-center ml-1" style="min-width: 20px; height: 20px; padding: 0 4px" aria-hidden="true">{{ flPickCount }}</span>\n          </button>\n          <div class="relative flex items-center px-2">\n            <span class="material-symbols text-2xl" @click="showFilterModal = true">'),
       ('    <modals-dialog v-model="showMoreMenuDialog"', '    <free-library-pick-panel v-if="flPick || showPick" v-model="showPick" />\n    <modals-dialog v-model="showMoreMenuDialog"'),
       ("      showSortModal: false,\n", "      showPick: false,\n      showSortModal: false,\n"),
       ("  computed: {\n", "  computed: {\n    flPick() {\n      const { state } = this.$freeLibrary\n      return this.page === 'library' && !!state.library?.pick && state.library.library_id === this.$store.state.libraries.currentLibraryId\n    },\n    flPickCount() {\n      return this.$freeLibrary.pickChips(this.$store.state.libraries.currentLibraryId).length\n    },\n"),
       ("v-if=\"page == 'library' || seriesBookPage\"", "v-if=\"page == 'library' || (seriesBookPage && !$freeLibrary.state.nested)\""),
       ("v-if=\"(page == 'library' && isBookLibrary) || seriesBookPage\"", "v-if=\"(page == 'library' && isBookLibrary) || (seriesBookPage && !$freeLibrary.state.nested)\""))

# ---------- the stop list in the menu, updates of the app ----------
change('components/app/SideDrawer.vue',
       ("          text: this.$strings.ButtonUserStats,\n          to: '/stats'\n        })\n", "          text: this.$strings.ButtonUserStats,\n          to: '/stats'\n        })\n        if (this.$freeLibrary.state.library?.stops) items.push({ icon: 'visibility_off', text: this.$strings.FreeLibraryStopList, to: '/stop-list' })\n"),
       ("        if (newVal) this.registerListener()\n", "        if (newVal) this.$freeLibrary.library()\n        if (newVal) this.$freeLibrary.updateStatus()\n        if (newVal) this.registerListener()\n"),
       ('        <div class="flex items-center">\n          <p class="text-xs">', '        <nuxt-link v-if="$freeLibrary.state.update && $freeLibrary.state.update.latest" to="/settings" class="flex items-center text-sm font-semibold py-3"><span class="material-symbols text-lg pr-2" aria-hidden="true">system_update</span>{{ $getString(\'FreeLibraryUpdateFound\', [$freeLibrary.state.update.latest]) }}</nuxt-link>\n        <nuxt-link v-if="user && $freeLibrary.state.module === \'old_module\'" to="/settings" class="flex items-center text-sm font-semibold py-3"><span class="material-symbols text-lg pr-2" aria-hidden="true">warning</span>{{ $strings.FreeLibraryModuleOldShort }}</nuxt-link>\n        <div class="flex items-center">\n          <p class="text-xs">'))
change('layouts/default.vue', ('    <readers-reader />\n', '    <readers-reader />\n    <free-library-update-window :key="`${currentLang}-update`" />\n'),
       ("      this.$eventBus.$emit('abs-ui-ready')\n", "      this.$eventBus.$emit('abs-ui-ready')\n      this.$freeLibrary.watchUpdates(this.$router)\n"))
change('components/app/Appbar.vue',
       ('class="h-7 mx-1.5" @click="clickShowSideDrawer">\n', 'class="relative h-7 mx-1.5" @click="clickShowSideDrawer">\n        <span v-if="$freeLibrary.state.update && $freeLibrary.state.update.latest" class="absolute rounded-full bg-yellow-400 border-2 border-primary" style="width: 14px; height: 14px; top: -3px; right: -4px" aria-hidden="true" />\n'))
# ---------- a book that is not on the server yet ----------
change('components/app/AudioPlayerContainer.vue',
       ("      const isLocal = libraryItemId.startsWith('local')\n      if (!isLocal) {\n        const hasPermission",
        "      if (await this.$freeLibrary.holdPlay(payload)) return this.$store.commit('setPlayerDoneStartingPlayback')\n\n"
        "      const isLocal = libraryItemId.startsWith('local')\n      if (!isLocal) {\n        const hasPermission"))

change('pages/settings.vue', ('    <!-- Display settings -->\n', '    <free-library-app-update />\n\n    <!-- Display settings -->\n'))

# ---------- name, links, icon ----------
change('pages/connect.vue',
       ('<h1 class="text-2xl">audiobookshelf</h1>', '<h1 class="text-2xl">Free Library</h1>\n        <p class="text-fg-muted">for Audiobookshelf</p>'),
       ('<p class="hidden absolute short:block top-1.5 left-12 p-2 text-xl">audiobookshelf</p>', '<p class="hidden absolute short:block top-1.5 left-12 p-2 text-xl">Free Library for Audiobookshelf</p>'),
       ('https://github.com/advplyr/audiobookshelf-app', REPO, 2))
change('pages/account.vue', ('https://github.com/advplyr/audiobookshelf-app', REPO, 2))
change('components/app/SideDrawer.vue', ('{{ $config.version }}', 'Free Library<br />for Audiobookshelf<br />{{ $config.freeLibraryVersion }} ({{ $config.version }})'))
change('capacitor.config.json', ('"com.audiobookshelf.app"', f'"{APP_ID}"'), ('"audiobookshelf-app"', '"Free Library for Audiobookshelf"'))
major, minor, patch = map(int, VERSION.split('.'))
change('android/app/build.gradle',
       ('applicationId "com.audiobookshelf.app"', f'applicationId "{APP_ID}"'),
       ('"appAuthRedirectScheme": "com.audiobookshelf.app"', f'"appAuthRedirectScheme": "{APP_ID}"'),
       ('versionCode 122', f"versionCode((project.findProperty('flCode') ?: {major * 10000 + minor * 100 + patch}) as Integer)"),
       ('versionName "0.14.3-beta"', f"versionName((project.findProperty('flName') ?: '{VERSION}') as String)\n    // where the app looks for its updates; the check of a release puts its own server here\n    resValue 'string', 'free_library_repository', (project.findProperty('flRepository') ?: 'https://api.github.com/repos/stiamon77/audiobookshelf-freelibrary-mod') as String"))
change('android/app/src/main/res/values/strings.xml',
       ('<string name="app_name">Audiobookshelf</string>', '<string name="app_name">Free Library for Audiobookshelf</string>'),
       ('<string name="title_activity_main">Audiobookshelf</string>', '<string name="title_activity_main">Free Library</string>'))
change('android/app/src/main/java/com/audiobookshelf/app/MainActivity.kt',
       ('import com.audiobookshelf.app.plugins.AbsLogger\n', 'import com.audiobookshelf.app.plugins.AbsLogger\nimport com.audiobookshelf.app.plugins.FreeLibraryUpdater\n'),
       ('    registerPlugin(AbsLogger::class.java)\n', '    registerPlugin(AbsLogger::class.java)\n    registerPlugin(FreeLibraryUpdater::class.java)\n'))
change('android/app/src/main/AndroidManifest.xml',
       ('    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />\n', '''    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
    <!-- The app updates itself: it does not come from a store -->
    <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />
    <uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />
    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />
    <uses-permission android:name="android.permission.UPDATE_PACKAGES_WITHOUT_USER_ACTION" />
'''),
       ('        <provider\n', '''        <service
            android:name=".plugins.FreeLibraryUpdateJob"
            android:exported="false"
            android:permission="android.permission.BIND_JOB_SERVICE" />

        <service
            android:name=".plugins.FreeLibraryWishJob"
            android:exported="false"
            android:permission="android.permission.BIND_JOB_SERVICE" />

        <receiver android:name=".plugins.FreeLibraryUpdateReceiver" android:exported="false">
            <intent-filter>
                <action android:name="android.intent.action.MY_PACKAGE_REPLACED" />
            </intent-filter>
        </receiver>

        <provider\n'''))
print(f'Free Library {VERSION} on {(here / "SOURCE").read_text().strip()}')
