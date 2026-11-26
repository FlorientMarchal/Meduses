const STORAGE_KEY = 'meduses-choices'

export function loadChoices() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}

export function saveChoices(choices) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(choices)) } catch {}
}

// Espèce pour laquelle les choix ont été faits : si on en prend une autre, les choix sont effacés
const SPECIES_KEY = 'meduses-choices-species'
export function loadChoicesSpecies() {
  try { return localStorage.getItem(SPECIES_KEY) || '' } catch { return '' }
}
export function saveChoicesSpecies(species) {
  try { localStorage.setItem(SPECIES_KEY, species) } catch {}
}

// Nom d'un choix : le mois et l'année de ses observations (« July 2024 », ou « Jan 2024 – Mar 2025 » s'il en couvre plusieurs)
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const monthOf = date => (typeof date === 'string' && /^\d{4}-\d{2}/.test(date)) ? date.slice(0, 7) : null
const monthLabel = key => `${MONTHS[Number(key.slice(5, 7)) - 1]} ${key.slice(0, 4)}`

export function choiceName(choice) {
  const months = choice.entries.map(e => monthOf(e.date)).filter(Boolean).sort()
  if (months.length === 0) return 'No date'
  const first = months[0]
  const last = months[months.length - 1]
  return first === last ? monthLabel(first) : `${monthLabel(first)} – ${monthLabel(last)}`
}

// Les choix sont toujours rangés du plus ancien au plus récent (date de leur première observation)
const sortKey = choice => choice.entries.map(e => e.date).filter(d => typeof d === 'string').sort()[0] ?? '9999'
export function sortChoices(choices) {
  choices.sort((a, b) => sortKey(a).localeCompare(sortKey(b)))
}
