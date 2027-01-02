import Vue from 'vue'
import { CapacitorHttp, registerPlugin } from '@capacitor/core'

const FRESH_MS = 30_000
const CARDS_MS = 120_000
const AWAY = ['stub', 'queued', 'loading']
/** Lists that the module gives better: a book stands there once, series stand inside series, ratings can sort. */
const LISTS = /^\/api\/libraries\/([\w-]+)\/(items|series|authors|personalized|search)\b/

/**
 * Opens a page. At the start of the app its own way to the shelves may come after ours and win, on a slow phone much later:
 * the page is opened again until it is over, unless the person has already touched the screen.
 */
async function settle(router, path, seconds) {
  let touched = false
  const touch = () => (touched = true)
  document.addEventListener('pointerdown', touch, { once: true, capture: true })
  window.addEventListener('popstate', touch, { once: true }) // the "back" of the phone
  for (let i = 0; i < 2 * seconds && !touched; i++) {
    if (router.currentRoute.path !== path) router.push(path).catch(() => {})
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  document.removeEventListener('pointerdown', touch, { capture: true })
  window.removeEventListener('popstate', touch)
}

const NOTHING = { len: [], has: [], mine: [], rating: null, voice: [], genre: [] }

/** Commands of the Free Library module. They go through the web server of Audiobookshelf with the listener's own token. */
export default function ({ app, store }) {
  /**
   * Not through $nativeHttp: it takes every 401 for the end of the session and signs the listener out,
   * but a module older than 0.11.2 answers 401 to any app.
   */
  const send = (method, path, data) =>
    CapacitorHttp.request({
      method,
      url: `${store.state.user.serverConnectionConfig?.address}/internal-api/free-library/my/${path}`,
      data,
      headers: { Authorization: `Bearer ${store.getters['user/getToken']}`, ...(data && { 'Content-Type': 'application/json' }) },
      connectTimeout: 8000,
      readTimeout: 60000
    })
  const ask = async (method, path, body) => {
    let result = await send(method, path, body)
    if (result.status === 401) {
      await app.$nativeHttp.get('/api/me') // gets a new token if this one has run out
      result = await send(method, path, body)
      if (result.status === 401) throw new Error('old_module')
    }
    const answer = result.data
    if (answer?.ok !== true) throw new Error(answer?.error || 'no_module')
    return answer.data
  }
  const lang = () => encodeURIComponent(Vue.prototype.$languageCodes.current || 'en-us')
  let kept = { server: null, at: 0, library: null }
  let authors = { at: 0, found: null }
  let wanted = new Set()
  let asking = null
  let watching = 0
  let timer = null
  let turn = 0
  const asked = {}
  let watched = null

  /** What the cards on the screen show. It is watched by them. */
  const state = Vue.observable({ library: null, cards: {}, loading: {}, nested: false, update: null, updateShown: false, module: null, waiting: null, wishes: null, picks: {} })

  const forget = () => {
    Object.keys(asked).forEach((id) => delete asked[id])
    authors = { at: 0, found: null }
  }

  /** In the morning Android asks the module itself what has come at night, with a key only for that. */
  const watchNews = ({ key }) =>
    key && freeLibrary.updater.watchWishes({ url: `${store.state.user.serverConnectionConfig?.address}/internal-api/free-library/my/news`, key }).catch(() => {}) // not Android
  store.subscribe(({ type }) => {
    if (type !== 'user/logout') return
    watched = null
    freeLibrary.updater.watchWishes({ url: '', key: '' }).catch(() => {})
  })

  /** While cards are shown: what is being downloaded, and did files come or go? */
  async function look() {
    timer = null
    if (!document.hidden && state.library) {
      const now = await ask('GET', 'active').catch(() => null)
      if (now) {
        const loading = {}
        now.queue.forEach((id) => (loading[id] = -1))
        now.loading.forEach(({ item, percent }) => (loading[item] = percent))
        if (JSON.stringify(loading) !== JSON.stringify(state.loading)) state.loading = loading
        if (state.library && now.version !== state.library.version) {
          forget()
          want(Object.keys(state.cards))
        }
        state.library = now.library_id ? now : null
      }
    }
    if (watching && !timer) timer = setTimeout(look, Object.keys(state.loading).length ? 4000 : 15000)
  }

  function want(ids) {
    const old = Date.now() - CARDS_MS
    ids.forEach((id) => id && !(asked[id] > old) && wanted.add(id))
    if (!wanted.size || asking) return
    asking = setTimeout(async () => {
      const items = [...wanted].slice(0, 200)
      items.forEach((id) => {
        wanted.delete(id)
        asked[id] = Date.now()
      })
      asking = null
      const cards = (await freeLibrary.library()) ? await ask('POST', 'cards', { items }).catch(() => null) : null
      if (cards) state.cards = { ...state.cards, ...cards }
      else items.forEach((id) => delete asked[id]) // no answer: the next card that shows the book asks again
      want([])
    }, 40)
  }

  const freeLibrary = {
    state,
    want,
    forget,
    /** A card came to the screen or left it. */
    watch() {
      watching += 1
      if (!timer) timer = setTimeout(look, 3000)
    },
    unwatch() {
      watching -= 1
    },
    /** Updates of the app itself; the work is done by Android's side. */
    updater: registerPlugin('FreeLibraryUpdater'),
    /** Follows the updates of the app; a tap on a notification opens the window or the settings. `router` comes when the app is ready. */
    async watchUpdates(router) {
      const bus = app.$eventBus
      /** An open window would stay above the new page */
      const show = (path, seconds) => {
        bus.$emit('close-modal')
        return settle(router, path, seconds)
      }
      const settings = () => show('/settings', 20)
      /** From the morning notification: "wish:item:…", "wish:play:…" or "wish:playlist:…" */
      const wish = async (what) => {
        const [, kind, id] = what.split(':')
        for (let i = 0; i < 60 && !store.state.user.user; i++) await new Promise((resolve) => setTimeout(resolve, 500)) // the app may be just starting
        if (!store.state.user.user || !id) return
        await show(kind === 'playlist' ? `/playlist/${id}` : `/item/${id}`, 6)
        if (kind === 'play') bus.$emit('play-item', { libraryItemId: id })
      }
      const open = ({ what }) => (what.startsWith('wish:') ? wish(what) : what === 'update' ? bus.$emit('free-library-update-window') : settings())
      const status = await this.updateStatus()
      if (!status) return // not Android
      this.updater.addListener('open', open)
      this.updater.addListener('update', (now) => {
        state.update = now
        bus.$emit('free-library-update')
      })
      if (status.open === 'settings') await settings()
      state.updateShown = true // the window may come now
      if (status.open?.startsWith('wish:')) wish(status.open)
      if (status.open === 'update') Vue.nextTick(() => open({ what: 'update' }))
    },
    async updateStatus() {
      state.update = await this.updater.status().catch(() => null)
      return state.update
    },
    /** Is this the library of the module? */
    isOurs: (libraryId) => !!libraryId && state.library?.library_id === libraryId,

    /** Like $nativeHttp.get, but lists of the module's library come from the module. If it does not answer, the server gives its own. */
    async get(path, options) {
      const library = LISTS.exec(path)?.[1]
      if (library && (await this.library())?.library_id === library) {
        const list = await ask('POST', 'page', { path }).catch(() => null)
        if (list) return list
      }
      return app.$nativeHttp.get(path.replace(/sort=freeLibrary\.\w+/, 'sort=media.metadata.title'), options)
    },
    /** The series with what is inside of it and above; null: a plain one */
    series: async (library, id) => ((await freeLibrary.library())?.library_id === library ? ask('POST', 'series', { library, id }).catch(() => null) : null),
    /** { name: [by the community, by this server] } */
    async authors() {
      if (!(await this.library())) return {}
      if (!authors.found || Date.now() - authors.at > CARDS_MS) authors = { at: Date.now(), found: ask('GET', 'authors').catch(() => ({})) }
      return authors.found
    },
    /** The conditions of "Choose books"; the same as in the browser */
    pickKinds: { len: ['1', '5', '10', '20', 'more'], has: ['sound', 'text', 'here'], mine: ['new', 'begun', 'done'], rating: [9, 8, 7] },
    /** What the shelf of the library is narrowed by. Kept until the app is closed. */
    pickOf: (library) => state.picks[library] || NOTHING,
    /** Everything that is chosen, in words, each with what would be left without it */
    pickChips(library) {
      const pick = this.pickOf(library)
      const { $strings, $getString } = Vue.prototype
      const plain = (kind, text) => this.pickKinds[kind].filter((value) => pick[kind].includes(value)).map((value) => ({ key: `${kind}-${value}`, text: $strings[`${text}_${value}`], less: { ...pick, [kind]: pick[kind].filter((one) => one !== value) } }))
      const named = (kind, text) => pick[kind].map(({ id, name }) => ({ key: `${kind}-${id}`, text: text(name), less: { ...pick, [kind]: pick[kind].filter((one) => one.id !== id) } }))
      return [
        ...plain('len', 'FreeLibraryPickLen'),
        ...plain('has', 'FreeLibraryPickChip'),
        ...named('voice', (name) => $getString('FreeLibraryPickVoiceOf', [name])),
        ...named('genre', (name) => name),
        ...plain('mine', 'FreeLibraryPickMine'),
        ...(pick.rating ? [{ key: 'rating', text: $getString('FreeLibraryPickRatingOf', [pick.rating]), less: { ...pick, rating: null } }] : [])
      ]
    },
    /** For the address of the shelf; empty: nothing is chosen */
    pickParam(library) {
      const { rating, ...lists } = this.pickOf(library)
      const param = {}
      for (const [kind, list] of Object.entries(lists)) if (list.length) param[kind] = list.map((one) => one.id ?? one)
      if (rating) param.rating = rating
      return Object.keys(param).length ? JSON.stringify(param) : ''
    },
    setPick(library, pick) {
      state.picks = { ...state.picks, [library]: pick || NOTHING }
      Vue.nextTick(() => app.$eventBus.$emit('free-library-pick')) // the shelf measures itself when the line above it is there
    },
    pickCounts(library, filter, find) {
      const params = new URLSearchParams()
      if (filter && filter !== 'all') params.set('filter', filter)
      const pick = this.pickParam(library)
      if (pick) params.set('pick', pick)
      return ask('POST', 'pick', { path: `/api/libraries/${library}/items?${params}`, find, lang: Vue.prototype.$languageCodes.current })
    },
    stops: () => ask('GET', 'stops'),
    search: (text) => ask('GET', `search?q=${encodeURIComponent(text)}&lang=${lang()}`),
    /** Puts an entry on the listener's own list or takes it off, and waits until the shelves are right again. */
    async setStop({ kind, id }, on) {
      let lists = await ask('POST', 'stop', { kind, id, on, common: false, lang: Vue.prototype.$languageCodes.current })
      for (let i = 0; i < 40 && lists.busy; i++) {
        await new Promise((resolve) => setTimeout(resolve, 500))
        lists = await ask('GET', 'stops')
      }
      forget()
      return lists
    },

    /** What the module lets this listener do; null: the server has no module */
    async library() {
      const server = store.getters['user/getServerConnectionConfigId']
      if (!server) return null
      if (kept.server === server && Date.now() - kept.at < FRESH_MS) return kept.library
      let module = 'ok'
      const library = await ask('GET', 'active').catch((error) => {
        module = ['old_module', 'no_module'].includes(error.message) ? error.message : null // null: no answer at all
        return null
      })
      state.module = module
      if (kept.server !== server) {
        forget()
        state.cards = {}
        state.loading = {}
      }
      if (library?.library_id && watched !== server) {
        watched = server
        ask('GET', 'wishes').then(watchNews, (error) => {
          if (error.message !== 'no_module' && watched === server) watched = null // no answer: asked again later; older modules know nothing of it
        })
      }
      kept = { server, at: Date.now(), library: library?.library_id ? library : null }
      state.library = kept.library
      return kept.library
    },
    item: (id) => ask('GET', `item?id=${encodeURIComponent(id)}&lang=${lang()}`),
    /** Books like this one, as cards; older modules know nothing of it */
    similar: (item) => ask('POST', 'similar', { item }).catch(() => []),
    voices: (id) => ask('GET', `voices?item=${encodeURIComponent(id)}`),
    async cards(items) {
      const cards = {}
      for (let i = 0; i < items.length; i += 200) Object.assign(cards, await ask('POST', 'cards', { items: items.slice(i, i + 200) }))
      return cards
    },
    async rate(item, kind, value) {
      const info = await ask('POST', 'rate', { item, kind, value, lang: Vue.prototype.$languageCodes.current })
      forget()
      return info
    },
    download: (item) => ask('POST', 'download', { items: [item] }),
    downloadMany: (items) => ask('POST', 'download', { items }),
    /** The list "Want to listen", for the page of its playlist */
    async loadWishes() {
      const list = await ask('GET', 'wishes').catch(() => null)
      if (list) state.wishes = list
    },
    async setWish(item, on) {
      const list = await ask('POST', 'wish', { items: [item], on, lang: Vue.prototype.$languageCodes.current })
      watchNews(list)
      return list
    },
    /**
     * Every play button comes through here. A book whose files are not on the server yet has only a stand-in: instead of it
     * the files are asked for, and the book starts when they are there. Resolves to true when it has to wait.
     */
    async holdPlay(payload, quiet = false) {
      const mine = ++turn
      state.waiting = null
      const id = payload.serverLibraryItemId || payload.libraryItemId
      if (payload.libraryItemId.startsWith('local') || payload.episodeId || payload.paused || !(await this.library())) return false
      const info = await this.item(id).catch(() => null)
      if (mine !== turn) return true
      if (!info || !AWAY.includes(info.state) || (info.state === 'stub' && !info.can_download)) return false
      if (info.state === 'stub' && !(await this.download(id).catch(() => null))) return false
      if (mine !== turn) return true
      state.waiting = id
      if (!quiet) Vue.prototype.$toast.info(Vue.prototype.$strings.FreeLibraryStartsToast)
      this.playWhenHere(id, payload, () => mine === turn)
      return true
    },
    async playWhenHere(id, payload, current) {
      while (current()) {
        await new Promise((resolve) => setTimeout(resolve, 3000))
        const now = await this.item(id).catch(() => undefined)
        if (!current()) return
        if (now === undefined || ['queued', 'loading'].includes(now?.state)) continue // no answer: the module may be restarting
        state.waiting = null
        const { $strings } = Vue.prototype
        if (now?.state === 'audio') {
          if (!document.hidden) return app.$eventBus.$emit('play-item', payload)
          // Android does not let an app start playing from the background: tell it when the listener is back
          const back = () => {
            if (document.hidden) return
            document.removeEventListener('visibilitychange', back)
            if (current()) Vue.prototype.$toast.success($strings.FreeLibraryReady)
          }
          document.addEventListener('visibilitychange', back)
        } else if (now?.error) {
          Vue.prototype.$toast.error(now.error === 'low_space' ? $strings.FreeLibraryNoRoomNote : $strings.FreeLibraryFailedNote)
        }
        return
      }
    },
    /** what: 'load', 'cancel'; answers what is known of the book */
    text: (item, what) => ask('POST', 'text', { item, do: what, lang: Vue.prototype.$languageCodes.current }),
    cancel: (item) => ask('POST', 'cancel', { items: [item] }),
    async setMain(item, mine) {
      const main = await ask('POST', 'main', { item, mine })
      forget()
      return main
    },
    /** Puts what the listener has ticked on his own stop list and waits until the shelves are right again. */
    async hide(item, kinds) {
      const hidden = await ask('POST', 'hide', { items: [item], kinds, common: [false] })
      for (let i = 0; i < 40 && (await ask('GET', 'stops')).busy; i++) await new Promise((resolve) => setTimeout(resolve, 500))
      forget()
      return hidden
    },

    number: (value, digits = 1) => new Intl.NumberFormat(Vue.prototype.$languageCodes.current, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value),
    size(bytes) {
      const text = (value, digits) => new Intl.NumberFormat(Vue.prototype.$languageCodes.current, { maximumFractionDigits: digits }).format(value)
      const { $strings, $getString } = Vue.prototype
      if (bytes >= 1e9) return $getString('FreeLibraryGigabytes', [text(bytes / 1e9, 1)])
      if (bytes > 0 && bytes < 1e6) return $getString('FreeLibraryKilobytes', [text(bytes / 1e3, 0)])
      return $strings && $getString('FreeLibraryMegabytes', [text(bytes / 1e6, bytes < 1e7 ? 1 : 0)])
    },
    /** The module writes ratings into the description for apps that do not know it. Here they stand in a row of their own. */
    withoutRatings: (html) =>
      (html || '')
        .replace(/\u2063[^\n<]*(\n|<br\s*\/?>)?/g, '')
        .replace(/<p>\s*<\/p>/g, '')
        .trim()
  }
  // "5 hr 36 min" in the listener's own language
  const english = Vue.prototype.$elapsedPretty
  Vue.prototype.$elapsedPretty = (seconds, useFullNames = false) => {
    const code = Vue.prototype.$languageCodes?.current || 'en-us'
    if (useFullNames || code.startsWith('en') || !(seconds >= 0)) return english(seconds, useFullNames)
    const unit = (value, name) => new Intl.NumberFormat(code, { style: 'unit', unit: name, unitDisplay: 'short' }).format(value)
    const minutes = Math.floor(seconds / 60)
    if (!minutes) return unit(Math.floor(seconds), 'second')
    if (minutes < 70) return unit(minutes, 'minute')
    return [unit(Math.floor(minutes / 60), 'hour'), minutes % 60 && unit(minutes % 60, 'minute')].filter(Boolean).join(' ')
  }
  // cards of the shelves are made outside of the page's tree, so it cannot be injected the usual way
  Vue.prototype.$freeLibrary = freeLibrary
  app.$freeLibrary = freeLibrary
}
