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
       ('        <div v-if="!isPodcast" class="absolute bottom-0 left-0 h-1 z-10', '        <free-library-cover-badge v-if="fl" :info="fl" :voices="flVoices.length" />\n        <div v-if="!isPodcast" class="absolute bottom-0 left-0 h-1 z-10'),
       ('            <ui-btn v-if="showPlay" color="success"', '            <free-library-file-button v-if="flAway" :info="fl" :busy="flBusy" @download="flDownload" @cancel="flCancel" />\n            <ui-btn v-else-if="showPlay" color="success"'),
       ('            <ui-btn color="primary" ' + BUTTON + ' @click="moreButtonPress">',
        '            <ui-btn v-if="fl && flLibrary && flLibrary.stops" color="primary" ' + BUTTON + ' :aria-label="$strings.FreeLibraryAddToStopList" @click="showStops = true">\n'
        '              <span class="material-symbols text-2xl" aria-hidden="true">visibility_off</span>\n            </ui-btn>\n'
        '            <ui-btn color="primary" ' + BUTTON + ' @click="moreButtonPress">'),
       ('          <div v-if="!isPodcast && progressPercent > 0" class="px-4 py-2',
        '          <p v-if="flNote" role="status" class="flex items-start text-sm pt-3 px-1"><span class="material-symbols text-lg leading-5 text-fg/70 pr-2" aria-hidden="true">info</span>{{ flNote }}</p>\n'
        '          <free-library-ratings v-if="fl" :info="fl" @open="showRatings = true" />\n\n'
        '          <div v-if="!isPodcast && progressPercent > 0" class="px-4 py-2'),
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
       ('      if (this.isPodcast || this.hasLocal) return false\n', '      if (this.isPodcast || this.hasLocal || this.flStub) return false\n'))

# ---------- name, links, icon ----------
change('pages/connect.vue',
       ('<h1 class="text-2xl">audiobookshelf</h1>', '<h1 class="text-2xl">Free Library</h1>\n        <p class="text-fg-muted">{{ $strings.FreeLibraryAppFor }}</p>'),
       ('<p class="hidden absolute short:block top-1.5 left-12 p-2 text-xl">audiobookshelf</p>', '<p class="hidden absolute short:block top-1.5 left-12 p-2 text-xl">Free Library</p>'),
       ('https://github.com/advplyr/audiobookshelf-app', REPO, 2))
change('pages/account.vue', ('https://github.com/advplyr/audiobookshelf-app', REPO, 2))
change('components/app/SideDrawer.vue', ('{{ $config.version }}', 'Free Library {{ $config.freeLibraryVersion }} ({{ $config.version }})'))
change('capacitor.config.json', ('"com.audiobookshelf.app"', f'"{APP_ID}"'), ('"audiobookshelf-app"', '"Free Library"'))
major, minor, patch = map(int, VERSION.split('.'))
change('android/app/build.gradle',
       ('applicationId "com.audiobookshelf.app"', f'applicationId "{APP_ID}"'),
       ('"appAuthRedirectScheme": "com.audiobookshelf.app"', f'"appAuthRedirectScheme": "{APP_ID}"'),
       ('versionCode 122', f'versionCode {major * 10000 + minor * 100 + patch}'),
       ('versionName "0.14.3-beta"', f'versionName "{VERSION}"'))
change('android/app/src/main/res/values/strings.xml',
       ('<string name="app_name">Audiobookshelf</string>', '<string name="app_name">Free Library</string>'),
       ('<string name="title_activity_main">Audiobookshelf</string>', '<string name="title_activity_main">Free Library</string>'))
print(f'Free Library {VERSION} on {(here / "SOURCE").read_text().strip()}')
