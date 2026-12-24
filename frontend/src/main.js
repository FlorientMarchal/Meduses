import { mount } from 'svelte'
import './app.css'
import App from './App.svelte'

// Après une mise à jour du site, une page restée ouverte cherche d'anciens fichiers qui n'existent plus : on recharge une fois
function reloadOnce(reason) {
  const key = 'meduses-reloaded'
  const last = Number(sessionStorage.getItem(key) || 0)
  if (Date.now() - last > 30000) {
    sessionStorage.setItem(key, String(Date.now()))
    console.warn('Rechargement de la page :', reason)
    location.reload()
  }
}
window.addEventListener('vite:preloadError', event => {
  event.preventDefault()
  reloadOnce('fichier du site introuvable')
})
window.addEventListener('unhandledrejection', event => {
  const message = String(event.reason?.message ?? event.reason ?? '')
  if (/dynamically imported module|Importing a module script failed|Failed to fetch dynamically/i.test(message)) {
    event.preventDefault()
    reloadOnce(message)
  } else {
    console.error(event.reason)
  }
})

const app = mount(App, {
  target: document.getElementById('app'),
})

export default app
