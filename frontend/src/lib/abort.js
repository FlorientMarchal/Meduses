// Un seul contrôleur pour toutes les requêtes : « Stop » les annule d'un coup.
let controller = new AbortController()

export const currentSignal = () => controller.signal

export function abortAll() {
  controller.abort()
  controller = new AbortController()
}
