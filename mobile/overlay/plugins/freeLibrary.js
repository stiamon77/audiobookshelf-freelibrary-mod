import Vue from 'vue'

const FRESH_MS = 30_000

/** Commands of the Free Library module. They go through the web server of Audiobookshelf with the listener's own token. */
export default function ({ app, store }, inject) {
  const ask = async (method, path, body) => {
    const answer = await app.$nativeHttp.request(method, `/internal-api/free-library/my/${path}`, body, { connectTimeout: 8000, readTimeout: 60000 })
    if (answer?.ok !== true) throw new Error(answer?.error || 'no_module')
    return answer.data
  }
  const lang = () => encodeURIComponent(Vue.prototype.$languageCodes.current || 'en-us')
  let kept = { server: null, at: 0, library: null }

  inject('freeLibrary', {
    /** What the module lets this listener do; null: the server has no module */
    async library() {
      const server = store.getters['user/getServerConnectionConfigId']
      if (!server) return null
      if (kept.server === server && Date.now() - kept.at < FRESH_MS) return kept.library
      const library = await ask('GET', 'active').catch(() => null)
      kept = { server, at: Date.now(), library: library?.library_id ? library : null }
      return kept.library
    },
    item: (id) => ask('GET', `item?id=${encodeURIComponent(id)}&lang=${lang()}`),
    voices: (id) => ask('GET', `voices?item=${encodeURIComponent(id)}`),
    cards: (items) => ask('POST', 'cards', { items }),
    rate: (item, kind, value) => ask('POST', 'rate', { item, kind, value, lang: Vue.prototype.$languageCodes.current }),
    download: (item) => ask('POST', 'download', { items: [item] }),
    cancel: (item) => ask('POST', 'cancel', { items: [item] }),
    setMain: (item, mine) => ask('POST', 'main', { item, mine }),
    /** Puts what the listener has ticked on his own stop list and waits until the shelves are right again. */
    async hide(item, kinds) {
      const hidden = await ask('POST', 'hide', { items: [item], kinds, common: [false] })
      for (let i = 0; i < 40 && (await ask('GET', 'stops')).busy; i++) await new Promise((resolve) => setTimeout(resolve, 500))
      return hidden
    },

    number: (value, digits = 1) => new Intl.NumberFormat(Vue.prototype.$languageCodes.current, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value),
    size(bytes) {
      const text = (value, digits) => new Intl.NumberFormat(Vue.prototype.$languageCodes.current, { maximumFractionDigits: digits }).format(value)
      const { $strings, $getString } = Vue.prototype
      if (bytes >= 1e9) return $getString('FreeLibraryGigabytes', [text(bytes / 1e9, 1)])
      return $strings && $getString('FreeLibraryMegabytes', [text(bytes / 1e6, bytes < 1e7 ? 1 : 0)])
    },
    /** The module writes ratings into the description for apps that do not know it. Here they stand in a row of their own. */
    withoutRatings: (html) =>
      (html || '')
        .replace(/\u2063[^\n<]*(\n|<br\s*\/?>)?/g, '')
        .replace(/<p>\s*<\/p>/g, '')
        .trim()
  })
}
