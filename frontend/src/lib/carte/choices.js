const CHOICES_KEY = 'meduses-choices'
const SPECIES_KEY = 'meduses-choices-species'
const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function loadChoices() {
  let choices = []
  try {
    const text = localStorage.getItem(CHOICES_KEY)
    if (text !== null) {
      const saved = JSON.parse(text)
      if (Array.isArray(saved)) {
        choices = saved
      }
    }
  } catch {
    choices = []
  }
  return choices
}

export function saveChoices(choices) {
  try {
    localStorage.setItem(CHOICES_KEY, JSON.stringify(choices))
  } catch {
  }
}

export function loadChoicesSpecies() {
  let species = ''
  try {
    const text = localStorage.getItem(SPECIES_KEY)
    if (text !== null) {
      species = text
    }
  } catch {
    species = ''
  }
  return species
}

export function saveChoicesSpecies(species) {
  try {
    localStorage.setItem(SPECIES_KEY, species)
  } catch {
  }
}

function monthOfDate(date) {
  let month = null
  if (typeof date === 'string' && /^\d{4}-\d{2}/.test(date)) {
    month = date.slice(0, 7)
  }
  return month
}

function monthText(month) {
  const year = month.slice(0, 4)
  const monthNumber = Number(month.slice(5, 7))
  return MONTH_NAMES[monthNumber - 1] + ' ' + year
}

export function choiceName(choice) {
  const months = []
  for (const entry of choice.entries) {
    const month = monthOfDate(entry.date)
    if (month !== null) {
      months.push(month)
    }
  }
  months.sort()

  let name = 'No date'
  if (months.length > 0) {
    const firstMonth = months[0]
    const lastMonth = months[months.length - 1]
    if (firstMonth === lastMonth) {
      name = monthText(firstMonth)
    } else {
      name = monthText(firstMonth) + ' – ' + monthText(lastMonth)
    }
  }
  return name
}

function earliestDate(choice) {
  const dates = []
  for (const entry of choice.entries) {
    if (typeof entry.date === 'string') {
      dates.push(entry.date)
    }
  }
  dates.sort()

  let earliest = '9999'
  if (dates.length > 0) {
    earliest = dates[0]
  }
  return earliest
}

export function sortChoices(choices) {
  choices.sort((first, second) => earliestDate(first).localeCompare(earliestDate(second)))
}
