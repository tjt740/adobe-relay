// Keep this application's caches within its mount, including persisted stores in dependencies.
;(function () {
  const prefix = 'newapi:/ai:'
  for (const name of ['localStorage', 'sessionStorage']) {
    let native
    try { native = window[name] } catch { continue }
    const names = () => {
      const result = []
      for (let i = 0; i < native.length; i += 1) {
        const key = native.key(i)
        if (key && key.startsWith(prefix)) result.push(key)
      }
      return result
    }
    const scoped = {
      key(index) { const k = names()[index]; return k ? k.slice(prefix.length) : null },
      get length() { return names().length },
      clear() { for (const k of names()) native.removeItem(k) },
      getItem(key) { return native.getItem(prefix + key) },
      removeItem(key) { native.removeItem(prefix + key) },
      setItem(key, value) { native.setItem(prefix + key, value) },
    }
    Object.defineProperty(window, name, {value: scoped, configurable: true})
  }
  window.addEventListener('storage', event => {
    if (event.key === null) return
    if (event.key.startsWith(prefix)) {
      Object.defineProperty(event, 'key', {value: event.key.slice(prefix.length)})
    } else {
      event.stopImmediatePropagation()
    }
  }, true)
})()
