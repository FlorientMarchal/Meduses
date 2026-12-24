<script>
  import { onMount, untrack } from 'svelte'
  import { API_URL } from './lib/config.js'
  import Carte from './lib/Carte.svelte'
  import Heatmap from './lib/Heatmap.svelte'
  import SideCard from './lib/SideCard.svelte'
  import { downloadSvg, downloadPng, standalone, compose, withTitle } from './lib/exportMap.js'
  import { setDark } from './lib/colors.js'
  import { choiceLabel } from './lib/carte/choices.js'
  import AboutModal from './lib/AboutModal.svelte'
  import lirmmLogo from './assets/lirmm-logo.png'
  import marbecLogo from './assets/marbec-logo-transparent.png'

  const API = API_URL

  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December']

  let exporting = $state(false)
  let exportTitle = $state(true)
  let exportError = $state('')
  let exportBusy = $derived(exporting || (compare ? (loadingRows || sides.some(side => paneBusy[side])) : (flowBusy || mapLoading)))
  function exportTitleText() {
    if (compare) {
      const rows = []
      for (let first = 0; first < sides.length; first += columns) {
        rows.push(sides.slice(first, first + columns).map(side => `${side}: ${applied[side]?.label ?? 'none'}`).join('   |   '))
      }
      return rows
    }
    let flowmaps = ''
    if (flowAll) {
      flowmaps = `${flowAllCount} flowmaps`
    } else if (flowChainSize > 0) {
      flowmaps = flowChainSize > 1 ? `${flowChainSize} flowmaps` : '1 flowmap'
    }
    return [shownPeriod(), speciesSearch || 'All species', flowmaps].filter(Boolean).join(' · ')
  }

  function onKeyDown(event) {
    const withModifier = event.ctrlKey || event.metaKey
    const key = event.key.toLowerCase()
    if (withModifier && (key === 'z' || key === 'y')) {
      const isTyping = event.target.matches('input:not([type=range]):not([type=checkbox]), textarea, select, [contenteditable]')
      if (!isTyping) {
        event.preventDefault()
        if (key === 'y' || event.shiftKey) {
          carte.redo(!compare)
        } else {
          carte.undo(!compare)
        }
      }
    }
  }

  function pageBackground() {
    for (const element of [document.querySelector('.stage'), document.body]) {
      const color = getComputedStyle(element).backgroundColor
      if (!/rgba\(.*, 0\)|transparent/.test(color)) {
        return color
      }
    }
    return '#fff'
  }

  function exportPanes() {
    const stage = document.querySelector('.stage').getBoundingClientRect()
    const panes = sides.slice(0, mountedCount).map((side, position) => {
      const mapParts = paneRefs[side].exportMap(`p${position}-`)
      return {
        ...mapParts,
        x: mapParts.rect.left - stage.left,
        y: mapParts.rect.top - stage.top,
      }
    })
    const svg = compose({
      width: stage.width,
      height: stage.height,
      panes,
      background: pageBackground(),
    })
    return { svg, width: stage.width, height: stage.height }
  }

  async function exportAs(format) {
    if (!carte || exportBusy) {
      return
    }
    exporting = true
    exportError = ''
    try {
      let svg, width, height
      if (compare) {
        ({ svg, width, height } = exportPanes())
      } else {
        const mapParts = carte.exportMap()
        svg = standalone(mapParts)
        width = mapParts.width
        height = mapParts.height
      }

      const today = new Date().toISOString().slice(0, 10)
      const name = `meduses-${today}`
      if (exportTitle) {
        const framed = withTitle(svg, width, height, exportTitleText(), today)
        svg = framed.svg
        height = framed.height
      }

      if (format === 'svg') {
        downloadSvg(svg, name)
      } else {
        await downloadPng(svg, width, height, name, 2)
      }
    } catch (error) {
      console.error(error)
      exportError = error?.message || 'The export failed'
    } finally {
      exporting = false
    }
  }

  function setCompare(on) {
    if (on === compare) {
      return
    }
    if (flowChainSize > 0 || flowAll) {
      carte.exitFlowmap()
    }
    lassoMode = false
    editing = false
    compare = on
  }
  let showFlowNeighbors = $state(true)

  let dark = $state((() => { try { return localStorage.getItem('meduses-theme') === 'dark' } catch { return false } })())
  $effect(() => {
    setDark(dark)
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    try { localStorage.setItem('meduses-theme', dark ? 'dark' : 'light') } catch {}
  })
  let showCrossHeat = $state(false)
  let flowRadius = $state(20)
  let flowWindow = $state(2)
  let flowOpacity = $state(1)
  let radiusShown = $state(20)
  let windowShown = $state(2)
  $effect(() => { radiusShown = flowRadius })
  $effect(() => { windowShown = flowWindow })
  let carte
  let flowList = $state([])
  let flowTotal = $state(0)
  let flowAll = $state(false)
  const MAX_ALL = 300
  let flowBusy = $state(false)
  let flowAllCount = $state(0)
  let flowMonthMax = $state(0)
  let flowMonthCount = $state(0)
  let flowZone = $state(false)
  let zones = $state({})
  let zoneName = $state('')
  function chooseZone(name) {
    zoneName = name
    if (name !== '') {
      carte.useZone(zones[name])
    }
  }
  $effect(() => { if (!flowZone) { zoneName = '' } })
  let splitMonths = $state(false)
  let spansMonths = $derived(flowTotal > flowMonthMax)
  let allLimit = $derived(splitMonths ? flowMonthMax : flowTotal)
  let flowNotice = $state('')
  let canUndo = $state(false)
  let canRedo = $state(false)
  let mapLoading = $state(false)
  let mapBlocked = $state(false)
  let editing = $state(false)
  let choiceModified = $state(false)
  let choiceList = $state([])
  let openChoices = $state({})
  let lastChoiceCount = -1
  $effect(() => {
    const choiceCount = choiceList.length
    if (choiceCount !== lastChoiceCount) {
      if (lastChoiceCount !== -1) {
        openChoices = {}
      }
      lastChoiceCount = choiceCount
    }
  })
  const choiceEntries = choiceIndex => {
    choiceList
    const entries = carte?.getChoiceEntries(choiceIndex) ?? []
    return entries.slice().sort((first, second) => String(first.date ?? '').localeCompare(String(second.date ?? '')))
  }
  let activeChoice = $state(-1)
  let flowChainSize = $derived(flowList.length)
  let candidateCount = $state(0)

  let speciesList = $state([])
  let speciesSearch = $state('')
  let periodChosen = $derived(selections.length > 0 || flowChainSize > 0 || flowAll || choiceList.length > 0 || compare || canUndo)
  let unlocked = $derived(species !== '' && periodChosen)
  let species = $derived(speciesList.find(item => item.name === speciesSearch)?.id ?? '')
  $effect(() => {
    const chosen = species
    if (!chosen || !carte) {
      return
    }
    const timer = setTimeout(() => carte.applySpecies(chosen), 800)
    return () => clearTimeout(timer)
  })
  let showSpeciesDropdown = $state(false)
  let filteredSpecies = $derived(
    speciesSearch === ''
      ? speciesList
      : speciesList.filter(item => item.name.toLowerCase().includes(speciesSearch.toLowerCase()))
  )

  function selectSpecies(chosenSpecies) {
    speciesSearch = chosenSpecies.name
    showSpeciesDropdown = false
  }

  function onSpeciesBlur() {
    setTimeout(() => { showSpeciesDropdown = false }, 150)
  }

  let yearFirst = $state(0)
  let yearLast = $state(0)
  let yearsLoaded = $state(false)
  let loadError = $state('')

  let selections = $state([])

  let compare = $state(false)
  let lassoMode = $state(false)
  // Une carte chargée garde son graphe en mémoire : 50 à 80 Mo selon le mois (mesuré sur 24 à 36 cartes). Au-delà de
  // SAFE_MAPS cartes, le navigateur demande confirmation ; MAX_MAPS est le plus qu'on charge en même temps. Les cases en
  // trop de « One year per column » sont grisées au lieu d'être refusées.
  const SAFE_MAPS = 24
  const MAX_MAPS = 36
  const MAX_CELLS = 120
  // A à Z, puis AA, AB… : une étiquette par carte
  const LETTERS = Array.from({ length: MAX_MAPS }, (_, index) => (index >= 26 ? 'A' : '') + String.fromCharCode(65 + (index % 26)))
  const forEachLetter = value => Object.fromEntries(LETTERS.map(letter => [letter, value]))
  // Mémoire approximative du navigateur pour `count` cartes chargées, au pic du chargement (mesuré : 4,4 à 5,3 Go de 24 à 36
  // cartes ; on ne l'affiche qu'au-delà de SAFE_MAPS)
  const memoryGb = count => Math.max(5, Math.round(2 + 0.09 * count))
  function confirmMaps(question) {
    return window.confirm(`${question}\n\nEach loaded map keeps its graph in memory (50 to 80 MB). A browser tab can crash on a computer with little memory.`)
  }
  let sides = $state(['A', 'B'])
  let columns = $state(2)
  let paneSource = $state(forEachLetter('period'))
  let applied = $state(forEachLetter(null))
  let paneBusy = $state(forEachLetter(false))
  let paneNotice = $state(forEachLetter(''))
  let paneRefs = $state({})
  // Heatmap / flowmap : le changement de vue est appliqué carte après carte (le calcul des croisements est lourd)
  let paneHeat = $state(forEachLetter(false))
  let heatToken = 0
  $effect(() => {
    const value = showCrossHeat
    sides.length
    untrack(() => {
      const token = ++heatToken
      const order = [...sides]
      const run = async () => {
        for (const side of order) {
          if (token !== heatToken) {
            return
          }
          const mounted = sides.indexOf(side) < mountedCount
          paneHeat[side] = value
          if (mounted) {
            await new Promise(resolve => setTimeout(resolve, 800))
            for (let waited = 0; waited < 60 && token === heatToken && paneBusy[side]; waited++) {
              await new Promise(resolve => setTimeout(resolve, 250))
            }
          }
        }
      }
      run()
    })
  })
  // Les cartes de comparaison sont créées ligne par ligne : la ligne suivante attend que la précédente ait fini de charger
  let shownPanes = $state(1)
  let rowCount = $derived(Math.ceil(sides.length / columns))
  let mountedCount = $derived(Math.min(sides.length, shownPanes))
  let loadingRows = $derived(compare && shownPanes < sides.length)
  $effect(() => {
    if (!compare || shownPanes >= sides.length) {
      return
    }
    const busy = sides.slice(0, mountedCount).some(side => paneBusy[side])
    if (busy) {
      return
    }
    const timer = setTimeout(() => {
      if (!sides.slice(0, mountedCount).some(side => paneBusy[side])) {
        shownPanes++
      }
    }, 300)
    return () => clearTimeout(timer)
  })
  // Bouton « Stop » de la comparaison : annule ce qui charge, arrête les calculs du serveur et vide les cartes
  // qui n'ont pas fini (les cartes déjà chargées restent)
  let compareBusy = $derived(compare && (loadingRows || sides.some(side => paneBusy[side])))
  function stopCompare() {
    // Seules les fusions attendues par les cartes de cette page sont arrêtées, jamais celles des autres visiteurs
    const keys = sides.flatMap((side, position) => position < mountedCount ? (paneRefs[side]?.mergeKeys() ?? []) : [])
    if (keys.length > 0) {
      fetch(`${API}/stop`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ keys }) }).catch(() => {})
    }
    sides.forEach((side, position) => {
      const mounted = position < mountedCount
      if (mounted && !paneBusy[side]) {
        return
      }
      if (mounted) {
        paneRefs[side]?.stopComputations()
      }
      paneSource[side] = 'period'
      applied[side] = null
      paneNotice[side] = ''
    })
    shownPanes = sides.length
    arrangeNotice = 'Loading stopped'
  }
  const rangesOf = list => list.map(range => `${range.y1}-${range.y2}:${range.m1}-${range.m2}`).join(',')
  // Fluidité : la carte qu'on manipule bouge seule en direct ; les autres suivent une fois le geste terminé,
  // l'une après l'autre, pour ne pas tout redessiner en même temps
  let lastZoom = $state(null)
  let paneZoom = $state({})
  let spreadTimers = []
  let spreadToken = 0
  let holding = false  // vrai tant qu'on tient la carte qu'on déplace (souris enfoncée, molette en cours)
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
  // Les autres cartes suivent une par une : la suivante ne bouge qu'une fois la précédente redessinée
  function spreadZoom(from, transform) {
    spreadTimers.forEach(clearTimeout)
    spreadTimers = []
    const token = ++spreadToken
    spreadTimers.push(setTimeout(async () => {
      for (const side of sides.filter(side => side !== from)) {
        while (holding && token === spreadToken) {
          await pause(100)
        }
        if (token !== spreadToken) {
          return
        }
        paneZoom[side] = transform
        await pause(150)
        for (let waited = 0; waited < 120 && token === spreadToken && paneBusy[side]; waited++) {
          await pause(100)
        }
      }
      if (token === spreadToken) {
        lastZoom = transform
      }
    }, 200))
  }

  // Au-delà de SAFE_MAPS cartes, on demande une fois (tant qu'on reste au-dessus, on ne redemande pas)
  function allowMaps(count) {
    if (count <= SAFE_MAPS || sides.length > SAFE_MAPS) {
      return true
    }
    return confirmMaps(`${count} maps need a lot of memory: up to about ${memoryGb(count)} GB for this page. Add them anyway?`)
  }

  function addRow() {
    const free = LETTERS.filter(letter => !sides.includes(letter))
    if (free.length >= columns && allowMaps(sides.length + columns)) {
      sides = [...sides, ...free.slice(0, columns)]
    }
  }

  function addColumn() {
    const free = LETTERS.filter(letter => !sides.includes(letter))
    const rowCount = sides.length / columns
    if (free.length < rowCount || !allowMaps(sides.length + rowCount)) {
      return
    }
    const next = []
    for (let row = 0; row < rowCount; row++) {
      next.push(...sides.slice(row * columns, (row + 1) * columns), free[row])
    }
    columns++
    sides = next
  }

  function removeRow(firstSide) {
    const index = sides.indexOf(firstSide)
    const rowSides = sides.slice(index, index + columns)
    sides = sides.filter(side => !rowSides.includes(side))
    for (const side of rowSides) {
      paneSource[side] = 'period'
      applied[side] = null
      paneNotice[side] = ''
      delete emptySlots[side]
    }
  }

  // Connexion au serveur : un bandeau apparaît si l'API ne répond plus, et disparaît tout seul au retour
  let offline = $state(false)
  onMount(() => {
    let misses = 0
    let timer
    const check = async () => {
      if (document.visibilityState !== 'hidden') {
        try {
          const controller = new AbortController()
          const timeout = setTimeout(() => controller.abort(), 6000)
          const response = await fetch(`${API}/health`, { signal: controller.signal, cache: 'no-store' })
          clearTimeout(timeout)
          misses = response.ok ? 0 : misses + 1
        } catch (e) {
          misses++
        }
        offline = misses >= 2
      }
      timer = setTimeout(check, offline ? 3000 : 10000)
    }
    timer = setTimeout(check, 10000)
    return () => clearTimeout(timer)
  })

  let view = $state(null)

  let leftEl
  let mapEl
  let heatmapEl
  let heatmapHidden = $state(false)
  let heatmapAnimating = false
  let animTimer = 0
  function toggleHeatmap() {
    heatmapAnimating = true
    heatmapHidden = !heatmapHidden
    clearTimeout(animTimer)
    animTimer = setTimeout(() => { heatmapAnimating = false; measureLeft() }, 500)
  }

  function measureLeft() {
    if (!leftEl || !mapEl || !heatmapEl) {
      return
    }
    if (heatmapAnimating || heatmapHidden) {
      return
    }
    const svg = heatmapEl.querySelector('svg:not(.chev)')
    if (!svg) {
      return
    }
    const svgHeight = svg.getBoundingClientRect().height
    const fullHeight = svgHeight * mapEl.clientWidth / heatmapEl.clientWidth
    const heatmapHeight = svg.parentElement.getBoundingClientRect().height - svgHeight + fullHeight
    heatmapEl.style.height = `${heatmapHeight}px`
  }

  onMount(() => {
    measureLeft()
    let frame = 0
    const later = () => { clearTimeout(frame); frame = setTimeout(() => requestAnimationFrame(measureLeft), 300) }
    const resizer = new ResizeObserver(later)
    resizer.observe(mapEl)
    resizer.observe(leftEl)
    resizer.observe(heatmapEl)
    const changes = new MutationObserver(later)
    changes.observe(leftEl, { childList: true, subtree: true, characterData: true })
    return () => { clearTimeout(frame); resizer.disconnect(); changes.disconnect() }
  })

  onMount(async () => {
    fetch(`${API}/zones`).then(response => response.ok ? response.json() : {}).then(list => { zones = list }).catch(() => {})
    try {
      const response = await fetch(`${API}/years`)
      if (!response.ok) {
        throw new Error(`server error ${response.status}`)
      }
      const years = await response.json()
      yearFirst = years.min
      yearLast = years.max
      yearsLoaded = true

      const speciesResponse = await fetch(`${API}/species`)
      if (!speciesResponse.ok) {
        throw new Error(`server error ${speciesResponse.status}`)
      }
      speciesList = await speciesResponse.json()
    } catch (error) {
      console.error(error)
      loadError = 'The server could not be reached: reload the page to try again'
    }
  })

  let ranges = $derived(rangesOf(selections))

  let mapZoomed = $state(false)
  let canReset = $derived(
    compare || flowBusy || mapLoading || selections.length > 0 || speciesSearch !== '' || flowChainSize > 0 || flowAll || mapZoomed || choiceList.length > 0 ||
    !showFlowNeighbors || showCrossHeat || flowRadius !== 20 || flowWindow !== 2 || flowOpacity !== 1
  )

  function resetAll() {
    // Tout arrêter d'abord : requêtes du navigateur, calculs du serveur, cartes de comparaison en cours de chargement
    sides.forEach((side, position) => {
      if (position < mountedCount) {
        paneRefs[side]?.stopComputations()
      }
    })
    carte.stopComputations()
    carte.clearZone()
    if (flowChainSize > 0 || flowAll) {
      carte.exitFlowmap()
    }
    carte.clearChoices()
    compare = false
    lassoMode = false
    selections = []
    speciesSearch = ''
    showSpeciesDropdown = false
    showFlowNeighbors = true
    showCrossHeat = false
    flowRadius = 20
    flowWindow = 2
    flowOpacity = 1
    carte.resetView()
  }

  const choiceText = choiceIndex => {
    const choice = choiceList[choiceIndex]
    if (!choice) {
      return ''
    }
    return choiceLabel(choice)
  }

  function showSide(side) {
    paneNotice[side] = ''
    const choiceIndex = +paneSource[side].slice(1)
    const entries = carte.getChoiceEntries(choiceIndex)
    if (!entries || entries.length === 0) {
      paneNotice[side] = 'This choice has no flowmap'
      return
    }
    applied[side] = { source: { entries }, label: choiceText(choiceIndex) }
  }

  let arrangeNotice = $state('')
  // Cases du « une année par colonne » où aucun choix n'existe (mois ou zone sans observation) : on l'écrit sur la carte
  let emptySlots = $state({})
  // Cases qu'on n'a pas chargées faute de place (trop de cartes) : affichées grisées, à la suite des cartes
  let greyedCells = $state([])
  let gridRows = $derived((sides.length + greyedCells.length) / columns)

  // Une année par colonne, un mois par ligne : chaque choix daté est placé à son (mois, année)
  function arrangeByYear() {
    arrangeNotice = ''
    const placed = []
    choiceList.forEach((_, index) => {
      const dates = (carte.getChoiceEntries(index) ?? []).map(entry => entry.date).filter(Boolean).sort()
      if (dates.length > 0) {
        placed.push({ index, year: +dates[0].slice(0, 4), month: +dates[0].slice(5, 7) })
      }
    })
    if (placed.length === 0) {
      arrangeNotice = 'No dated choice to arrange'
      return
    }
    const years = [...new Set(placed.map(item => item.year))].sort()
    const months = [...new Set(placed.map(item => item.month))].sort((a, b) => a - b)
    const cells = years.length * months.length
    if (cells > MAX_CELLS) {
      arrangeNotice = `Too many maps (${years.length} years × ${months.length} months, max ${MAX_CELLS})`
      return
    }
    // Les cartes sont chargées par lignes entières ; les cases en trop sont grisées. Au-delà de SAFE_MAPS cartes, on demande
    // confirmation : si c'est refusé, seules SAFE_MAPS cartes sont chargées, mais la grille entière reste visible.
    const wholeRows = count => count < cells && count >= years.length ? count - (count % years.length) : count
    const safe = wholeRows(SAFE_MAPS)
    let loaded = wholeRows(Math.min(cells, MAX_MAPS))
    if (loaded > safe) {
      const heavy = `${loaded} maps need a lot of memory: up to about ${memoryGb(loaded)} GB for this page.`
      const intro = cells > loaded ? `${cells} maps are too many to load at once. ${heavy}` : heavy
      const ok = cells > loaded ? `OK loads ${loaded} maps and greys out the ${cells - loaded} others.` : `OK loads all ${loaded} maps.`
      if (!confirmMaps(`${intro}\n\n${ok} Cancel loads only ${safe} and greys out the ${cells - safe} others.`)) {
        loaded = safe
      }
    }
    const next = LETTERS.slice(0, loaded)
    for (const side of LETTERS) {
      paneSource[side] = 'period'
      applied[side] = null
      paneNotice[side] = ''
    }
    emptySlots = {}
    const zonesOfChoices = [...new Set(placed.map(item => choiceList[item.index]?.zone ?? ''))]
    const zoneText = zonesOfChoices.length === 1 && zonesOfChoices[0] !== '' ? zonesOfChoices[0] : (zoneName || (flowZone ? 'the selected zone' : ''))
    const where = zoneText ? `${zoneText}, ` : ''
    months.forEach((month, row) => years.forEach((year, column) => {
      const index = row * years.length + column
      if (index < loaded && !placed.some(item => item.month === month && item.year === year)) {
        emptySlots[next[index]] = `${where}${MONTHS[month - 1]} ${year}`
      }
    }))
    for (const item of placed) {
      const index = months.indexOf(item.month) * years.length + years.indexOf(item.year)
      if (index < loaded) {
        paneSource[next[index]] = `c${item.index}`
        showSide(next[index])
      }
    }
    const greyed = []
    for (let index = loaded; index < cells; index++) {
      const month = months[Math.floor(index / years.length)]
      const year = years[index % years.length]
      greyed.push({ label: `${MONTHS[month - 1]} ${year}`, empty: !placed.some(item => item.month === month && item.year === year) })
    }
    greyedCells = greyed
    if (greyed.length > 0) {
      arrangeNotice = `Showing ${loaded} of ${cells} maps: the ${greyed.length} others are greyed out to save memory`
    }
    columns = years.length
    sides = next
    lastZoom = null
    paneZoom = {}
  }

  $effect(() => {
    if (compare) {
      return
    }
    untrack(() => {
      sides = ['A', 'B']
      columns = 2
      shownPanes = 1
      paneSource = forEachLetter('period')
      applied = forEachLetter(null)
      paneNotice = forEachLetter('')
      emptySlots = {}
      greyedCells = []
      lastZoom = null
    paneZoom = {}
    })
  })

  $effect(() => {
    const choiceCount = choiceList.length
    untrack(() => {
      for (const side of LETTERS) {
        if (paneSource[side].startsWith('c') && +paneSource[side].slice(1) >= choiceCount) {
          paneSource[side] = 'period'
        }
      }
    })
  })

  function selectionLabel(range) {
    let years = `${range.y1} – ${range.y2}`
    if (range.y1 === range.y2) {
      years = `${range.y1}`
    }
    if (range.m1 === 1 && range.m2 === 12) {
      return years
    }
    if (range.m1 === range.m2) {
      return `${MONTHS[range.m1 - 1]} ${years}`
    }
    return `${MONTHS[range.m1 - 1]} – ${MONTHS[range.m2 - 1]} ${years}`
  }

  function shownPeriod() {
    return activeChoice >= 0 && choiceList[activeChoice] ? choiceList[activeChoice].period : periodLabel()
  }

  function periodLabel() {
    if (selections.length === 0) {
      return `${yearFirst} – ${yearLast}`
    }
    if (selections.length === 1) {
      return selectionLabel(selections[0])
    }
    return `${selections.length} selections`
  }

</script>

<svelte:window onkeydown={onKeyDown} />

<div class="page">
  {#if offline}<div class="offline" role="alert">Connection to the server lost. Retrying…</div>{/if}
  <header>
    <h1>Jellyfish Dynamics</h1>
    <div class="logos">
      <AboutModal />
      <img src={lirmmLogo} alt="LIRMM" width="480" height="171" />
      <img src={marbecLogo} alt="MARBEC" class="marbec" width="420" height="258" />
    </div>
  </header>

  <aside class="left" bind:this={leftEl}>
    <div class="filters-head">
      <h2>Filters</h2>
      <label class="switch" title="Switch between light and dark theme">
        <input type="checkbox" bind:checked={dark} />
        <span class="track"></span>
        Dark
      </label>
    </div>

    <label class="search">
      Taxonomy
      <div class="dropdown-wrap">
        <div class="combo" class:open={showSpeciesDropdown}>
          <input bind:value={speciesSearch} placeholder="Choose a species…"
            onfocus={() => showSpeciesDropdown = true} onblur={onSpeciesBlur} />
          <button type="button" class="chevron" tabindex="-1" aria-label="Open species list"
            onmousedown={(e) => e.preventDefault()}
            onclick={() => showSpeciesDropdown = !showSpeciesDropdown}>
            <svg width="12" height="8" viewBox="0 0 12 8"><path d="M1 1l5 5 5-5" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </button>
        </div>
        {#if showSpeciesDropdown && filteredSpecies.length > 0}
          <ul class="dropdown">
            {#each filteredSpecies as s}
              <li>
                <button type="button" onmousedown={() => selectSpecies(s)}>
                  <span class="name">{s.name}{#if s.rank} <span class="rank">({s.rank})</span>{/if}</span>
                  <span class="count">{s.count} obs.</span>
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    </label>
    {#if speciesSearch !== ''}
      <button class="clear" onclick={() => speciesSearch = ''}>Change species</button>
    {/if}
    {#if loadError}
      <div class="start-hint load-error" role="alert">{loadError}</div>
    {:else if !species}
      <div class="start-hint">① Start by choosing a taxon: the next steps unlock afterwards.</div>
    {:else if !periodChosen}
      <div class="start-hint">② Now choose a period in the heatmap at the bottom (click a month, or drag over several): everything else unlocks afterwards.</div>
    {/if}
    <div class="gated" class:locked={!unlocked} inert={!unlocked}>

    <div class="toggles">
      <div class="toggle-row" title="Flowmaps, or the heatmap of their crossings">
        <span class="toggle-label">View</span>
        <div class="toggle-line"><span class:on={!showCrossHeat}>Flowmap</span>
        <label class="switch"><input type="checkbox" bind:checked={showCrossHeat} aria-label="View: flowmap or crossings heatmap" /><span class="track"></span></label>
        <span class:on={showCrossHeat}>Heatmap</span></div>
      </div>
      <div class="toggle-row" title="Show the points of all the observations of the selection, and their neighbors (in green)">
        <span class="toggle-label">Observations</span>
        <div class="toggle-line"><span class:on={showFlowNeighbors}>Show</span>
        <label class="switch"><input type="checkbox" bind:checked={() => !showFlowNeighbors, v => showFlowNeighbors = !v} aria-label="Observations: show or hide" /><span class="track"></span></label>
        <span class:on={!showFlowNeighbors}>Hide</span></div>
      </div>
      <div class="neighbor-settings">
        <label>Search radius: {radiusShown} km
          <input type="range" min="5" max="100" step="5" value={radiusShown} style="--pct: {(radiusShown - 5) / 95 * 100}%"
            oninput={e => radiusShown = +e.currentTarget.value} onchange={e => flowRadius = +e.currentTarget.value} />
        </label>
        <label>Date window: ± {windowShown} days
          <input type="range" min="1" max="5" value={windowShown} style="--pct: {(windowShown - 1) / 4 * 100}%"
            oninput={e => windowShown = +e.currentTarget.value} onchange={e => flowWindow = +e.currentTarget.value} />
        </label>
        <label>Flowmap opacity: {Math.round(flowOpacity * 100)} %
          <input type="range" min="10" max="100" step="5" value={flowOpacity * 100} style="--pct: {(flowOpacity * 100 - 10) / 90 * 100}%"
            oninput={e => flowOpacity = +e.currentTarget.value / 100} />
        </label>
      </div>
      {#if showFlowNeighbors && !compare && (flowChainSize > 0 || flowAll)}
        <div class="flow-hint">
          {#if candidateCount > 0}
            {candidateCount} neighbors (green): click one to add it to the selection.
          {:else if mapLoading}
            Searching neighbors…
          {:else}
            No neighbor found: widen the radius or the window.
          {/if}
        </div>
      {/if}
    </div>
    <div class="tabs" role="tablist" aria-label="Usage">
      <button type="button" role="tab" aria-selected={!compare} class:on={!compare} onclick={() => setCompare(false)}
        title="Pick flowmaps: one, a whole month or a lasso selection">Select</button>
      <button type="button" role="tab" aria-selected={compare} class:on={compare} onclick={() => setCompare(true)}
        title="Compare saved selections side by side">Compare</button>
    </div>
    <div class="flow-card">
       <fieldset class="rest">
        <section class="fsec">
          {#if compare}
            <div class="section-head"><h3>Compare</h3></div>
            <div class="month-guide">
              <span>Each map shows one of your saved choices. Pick the choice with the menu at the top of each map, or place them all at once:</span>
              <button type="button" disabled={choiceList.length === 0} onclick={arrangeByYear}
                title="One year per column, one month per row">⊞ One year per column</button>
              <span>All maps move together: drag or zoom in one and the others follow. {gridRows > 2 ? 'Ctrl or Cmd + wheel to zoom, the plain wheel scrolls the page.' : ''}</span>
              {#if arrangeNotice}<span class="zone-warning">{arrangeNotice}</span>{/if}
              {#if choiceList.length === 0}<span class="zone-warning">No saved choice yet: go to Select, pick flowmaps and press “Save as a choice”.</span>{/if}
            </div>
          {:else}
          <div class="section-head">
            <h3>Selection</h3>
            <div class="history">
              <button type="button" disabled={!canUndo} title="Undo (Ctrl + Z)" aria-label="Undo" onclick={() => carte.undo(!compare)}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 14 4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" /></svg>
              </button>
              <button type="button" disabled={!canRedo} title="Redo (Ctrl + Shift + Z)" aria-label="Redo" onclick={() => carte.redo(!compare)}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 14 5-5-5-5" /><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" /></svg>
              </button>
            </div>
          </div>
          {#if flowZone}
            <div class="month-guide zone-guide">
              <strong>✎ Zone kept{zoneName ? `: ${zoneName}` : ''}</strong>
              <span>Pick a period in the heatmap (for example one or two years: drag over several columns) and the flowmaps of this zone are recomputed automatically.</span>
              {#if spansMonths}
                <span class="zone-warning">This period covers {flowMonthCount} months: combining them into one flowmap is very slow and hard to read.</span>
                <label class="split-months">
                  <input type="checkbox" bind:checked={splitMonths} />
                  <span>Split by month <small>One flowmap per month, saved in Choices.</small></span>
                </label>
              {/if}
              <button type="button" onclick={() => carte.clearZone()}>Forget the zone</button>
            </div>
          {/if}
          {#if Object.keys(zones).length > 0 && !(flowChainSize > 0 || flowAll)}
            <label class="zone-pick" title="Predefined areas: pick one, then a year in the heatmap. Their yearly flowmaps are precomputed, so they appear quickly.">
              Zone
              <select value={zoneName} onchange={e => chooseZone(e.currentTarget.value)}>
                <option value="">Draw with the lasso, or pick a zone…</option>
                {#each Object.keys(zones) as name}<option value={name}>{name}</option>{/each}
              </select>
            </label>
          {/if}
          {#if flowChainSize === 0 && !flowAll}
            <div class="flow-step"><span>{showFlowNeighbors ? `Click a station on the map` : 'Set Observations to Show, then click a station'}, or use the lasso to pick several.</span></div>
            <div class="tools-row">
              <button type="button" class="all" disabled={flowTotal === 0 || allLimit > MAX_ALL}
                title={allLimit > MAX_ALL ? `Select a shorter period in the heatmap (max ${MAX_ALL}${splitMonths ? ' per month' : ''})` : ''}
                onclick={() => carte.showAll()}>
                {#if splitMonths && spansMonths}Show {flowMonthCount} months, one flowmap each{:else}Show all {flowTotal}{spansMonths ? ' together' : ''}{/if}
              </button>
              <button type="button" class:on={lassoMode} onclick={() => { lassoMode = !lassoMode }}
                title="Click, then draw a loop on the map around the stations to select (Shift + drag also works)">{lassoMode ? '✎ Drawing… (Esc)' : '✎ Lasso'}</button>
            </div>
            {#if spansMonths}
              <div class="month-guide">
                <strong>Your selection covers {flowMonthCount} months ({flowTotal} flowmaps).</strong>
                <label class="split-months">
                  <input type="checkbox" bind:checked={splitMonths} />
                  <span>Split by month
                    <small>{#if splitMonths}On: one flowmap per month. They are saved in Choices and you can show several side by side in Compare.{:else}Off: all months are drawn together in one combined flowmap. Tick to get one flowmap per month instead.{/if}</small>
                  </span>
                </label>
              </div>
            {/if}
            {#if allLimit > MAX_ALL}
              <div class="flow-hint">Too many{splitMonths ? ' in one month' : ''}: {spansMonths && !splitMonths ? 'tick “Split by month”, or ' : ''}click a month in the heatmap to narrow down (max {MAX_ALL}).</div>
            {/if}
          {:else if !flowAll && !(activeChoice >= 0 && !choiceModified)}
            <ul class="flow-items">
              {#each flowList as f, i}
                <li>
                  <i class="dot"></i>
                  <span class="flow-item-text">{f.date ?? 'No date'} · {f.species}{#if i === 0} <em class="first">start</em>{/if}</span>
                  <button type="button" class="x" title="Remove this flowmap" onclick={() => carte.removeOne(f.record)}>×</button>
                </li>
              {/each}
            </ul>
          {/if}

          {#if flowChainSize > 0 || flowAll}
            <div class="sel-actions">
              {#if activeChoice >= 0 && choiceModified}
                <button type="button" class="primary" onclick={() => carte.saveChoice(true)}>Update this choice</button>
                <button type="button" onclick={() => carte.saveChoice(false)}>Save as a new choice</button>
              {:else if activeChoice < 0}
                <button type="button" class="primary" onclick={() => carte.saveChoice(false)}>Save as a choice</button>
              {/if}
              <div class="tools-row">
                <button type="button" class:on={editing} onclick={() => carte.toggleEdit()}
                  title="Show the available points to add or remove flowmaps">{editing ? 'Done editing' : 'Edit selection'}</button>
                <button type="button" class:on={lassoMode} onclick={() => { lassoMode = !lassoMode }}
                  title="Click, then draw a loop on the map around the stations to add (Shift + drag also works)">{lassoMode ? '✎ Drawing… (Esc)' : '✎ Lasso'}</button>
              </div>
              <button type="button" class="link" onclick={() => carte.exitFlowmap()} title="Leave this display (your saved choices stay) and start a new selection">Start a new selection <kbd>Esc</kbd></button>
            </div>
            {#if editing}
              <div class="flow-hint">Editing: click a station to add its flowmap (or remove it if it is already selected), <b class="keys">Shift + drag</b> adds several.</div>
            {/if}
          {/if}
          {/if}
          <div class="choices-head">
            <h4>My choices</h4>
            {#if choiceList.length > 0}<span class="choices-count">{choiceList.length}</span>{/if}
          </div>
          {#if choiceList.length === 0}
            <div class="choices-empty">No saved choice yet. Pick stations on the map, then press “Save as a choice”.</div>
          {:else}
            <ul class="choice-cards">
              {#each choiceList as choice, index}
                <li class="choice-card" class:active={activeChoice === index}>
                  <div class="choice-top">
                    <button type="button" class="choice-main" title="Show this choice on the map" onclick={() => carte.showChoice(index)}>
                      <span class="choice-name">{choice.name}</span>
                      <span class="choice-meta">{choice.period} · {choice.count} obs</span>
                    </button>
                    <button type="button" class="choice-del" title="Delete this choice" aria-label="Delete {choice.name}" onclick={() => carte.removeChoice(index)}>×</button>
                  </div>
                  <button type="button" class="choice-toggle" aria-expanded={!!openChoices[index]} onclick={() => openChoices[index] = !openChoices[index]}>
                    {openChoices[index] ? '▾ Hide these observations' : '▸ See these observations'}
                  </button>
                  {#if openChoices[index]}
                    <ul class="choice-obs">
                      {#each choiceEntries(index) as entry}
                        <li>
                          <span class="obs-date">{entry.date ?? 'No date'}</span><span class="obs-species">{entry.species}</span>
                          <button type="button" class="obs-del" title="Remove this obs from {choice.name}" aria-label="Remove obs {entry.date ?? ''} from {choice.name}" onclick={() => carte.removeChoiceEntry(index, entry.record)}>×</button>
                        </li>
                      {/each}
                    </ul>
                  {/if}
                </li>
              {/each}
            </ul>
          {/if}
          {#if flowNotice}<div class="flow-hint">{flowNotice}</div>{/if}
          {#if flowBusy || mapLoading}<button type="button" class="stop-all" onclick={() => carte.stopComputations()}>Stop all computations</button>{/if}
        </section>

       </fieldset>
    </div>
    <div class="period">Showing: {periodLabel()}</div>
    <div class="export" title="Download the map as displayed, with its legend">
      <span>Export</span>
      <label class="export-title" title="Add a line above the map with the period, species and number of flowmaps (or the two sides), and the date"><input type="checkbox" bind:checked={exportTitle} /> Title</label>
      <button type="button" disabled={exportBusy} onclick={() => exportAs('png')}>PNG</button>
      <button type="button" disabled={exportBusy} onclick={() => exportAs('svg')}>SVG</button>
    </div>
    {#if exportBusy && !exporting}<div class="flow-hint">Wait for the computation to finish to export.</div>{/if}
    {#if exportError}<div class="flow-hint">{exportError}</div>{/if}
    <button class="reset" disabled={!canReset} onclick={resetAll}
      title="Resets everything: period, species, all options and the map view">
      Reset
    </button>
    </div>
  </aside>

  <main class="map-area" class:locked={!unlocked} inert={!unlocked} bind:this={mapEl}>
    {#if compare}
      <div class="compare" style="--stage-height: {gridRows > 2 ? 'auto' : '100%'}">
        <div class="stage-actions">
          <button type="button" disabled={choiceList.length === 0} onclick={arrangeByYear}
            title="Place your saved choices automatically: one year per column, one month per row">⊞ One year per column</button>
          <button type="button" disabled={sides.length + columns > LETTERS.length} onclick={addRow}
            title={sides.length + columns > LETTERS.length ? `At most ${LETTERS.length} maps` : 'Add a new row of maps'}>+ Add a row</button>
          <button type="button" disabled={sides.length + sides.length / columns > LETTERS.length || columns >= 6} onclick={addColumn}
            title={sides.length + sides.length / columns > LETTERS.length ? `At most ${LETTERS.length} maps` : columns >= 6 ? 'At most 6 columns' : 'Add a new column of maps'}>+ Add a column</button>
          {#if compareBusy}<button type="button" class="stop-compare" onclick={stopCompare}
            title="Stop loading the maps and the server computations">■ Stop</button>{/if}
          {#if arrangeNotice}<span class="arrange-notice">{arrangeNotice}</span>{/if}
        </div>
        <div class="stage" class:scrolling={gridRows > 2} style="--columns: {columns}">
        {#each sides as side, position (side)}
          {#if position >= mountedCount}
            <div class="pane pending">Loading maps…</div>
          {:else}
          {@const isLeft = position % columns < columns / 2}
          {@const startsRow = position % columns === 0}
          <div class="pane" class:waiting={paneSource[side] === 'period'} class:empty-slot={!!emptySlots[side] && paneSource[side] === 'period'}>
            <svelte:boundary onerror={e => console.error('pane', e)}>
            <Carte bind:this={paneRefs[side]} {dark} source={applied[side]?.source ?? null} title={applied[side]?.label ?? ''} legendSide="left"
              readonly wheelNeedsCtrl={gridRows > 2} {species} {ranges} bind:loading={paneBusy[side]}
              showCrossHeat={paneHeat[side]} {showFlowNeighbors} {flowRadius} {flowWindow} {flowOpacity}
              syncTransform={paneZoom[side] ?? lastZoom} onzoomed={transform => spreadZoom(side, transform)} ongesture={state => { holding = state }} />
              {#snippet failed(error, reset)}
                <div class="pane-failed"><p>This map could not be displayed.</p><button onclick={reset}>Retry</button></div>
              {/snippet}
            </svelte:boundary>
            {#if emptySlots[side] && paneSource[side] === 'period'}
              <div class="pane-empty">No observations in {emptySlots[side]}</div>
            {/if}
            <SideCard {side} onRight={!isLeft} centered={paneSource[side] === 'period'} bind:source={paneSource[side]} choices={choiceList}
              notice={paneNotice[side]} onshow={() => showSide(side)} />
            {#if sides.length > columns && startsRow}
              <button type="button" class="remove-row" title="Remove this row of maps" onclick={() => removeRow(side)}>× Remove row</button>
            {/if}
          </div>
          {/if}
        {/each}
        {#each greyedCells as cell}
          <div class="pane pending greyed" title="This map is not loaded, to save memory">
            <strong>{cell.label}</strong>
            <span>{cell.empty ? 'No observations' : 'Not loaded (too many maps)'}</span>
          </div>
        {/each}
        </div>
        <div class="stage-actions">
          <button type="button" disabled={sides.length + columns > LETTERS.length} onclick={addRow}
            title={sides.length + columns > LETTERS.length ? `At most ${LETTERS.length} maps` : 'Add a new row of maps'}>+ Add a row</button>
        </div>
      </div>
    {/if}
    <div class="pane" class:gone={compare}>
    <svelte:boundary onerror={e => console.error('map', e)}>
    <Carte {dark} zoneLabel={zoneName || (flowZone ? 'the selected zone' : '')} bind:lassoMode bind:this={carte} bind:view bind:flowList bind:candidateCount bind:flowTotal bind:flowAll bind:flowBusy bind:flowAllCount bind:flowMonthMax bind:flowMonthCount bind:flowZone
      bind:choiceList bind:activeChoice bind:zoomed={mapZoomed} bind:loading={mapLoading} bind:blocked={mapBlocked} bind:editing bind:choiceModified bind:flowNotice bind:canUndo bind:canRedo
      {species} {splitMonths} {showFlowNeighbors} {showCrossHeat} {flowRadius} {flowWindow} {flowOpacity} {ranges} selectionLabels={selections.map(selectionLabel)} />
      {#snippet failed(error, reset)}
        <div class="pane-failed"><p>The map hit an error.</p><button onclick={reset}>Reload the map</button></div>
      {/snippet}
    </svelte:boundary>
    </div>
  </main>

  <section class="heatmap-area" bind:this={heatmapEl} class:collapsed={heatmapHidden}>
    <button class="heatmap-toggle" onclick={toggleHeatmap}
      title={heatmapHidden ? 'Show the crossings heatmap' : 'Hide the heatmap to give more room to the map'}
      aria-label={heatmapHidden ? 'Show the heatmap' : 'Hide the heatmap'} aria-expanded={!heatmapHidden}>
      <svg class="chev" width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d={heatmapHidden ? 'M2 9l5-5 5 5' : 'M2 5l5 5 5-5'} fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>
    <div class:locked={!species || mapBlocked || compare} inert={!species || mapBlocked || compare}>
    {#if yearsLoaded}
      <Heatmap {view} {species} {yearFirst} {yearLast} {selections} onselect={list => { selections = list }} />
    {/if}
    </div>
  </section>
</div>

<style>
  .page {
    display: grid;
    height: 100vh;
    height: 100dvh;
    overflow: hidden;   /* la heatmap repliée dépasse vers le bas : sans ça, la page entière défilait dans le vide */
    gap: 1rem;
    padding: 0.5rem 1rem;
    box-sizing: border-box;
    grid-template-columns: 260px 2fr 1fr;
    grid-template-rows: auto minmax(200px, 1fr) auto;
    align-content: start;
    grid-template-areas:
      "header header  header"
      "left   map     map"
      "left   heatmap heatmap";
  }

  header { grid-area: header; display: flex; align-items: center; justify-content: space-between; margin: -0.4rem 0 -0.8rem; }
  header h1 { margin: 0; }
  .logos {
    display: flex;
    align-items: center;
    gap: 0.8rem;
  }
  .switch {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.85rem;
    cursor: pointer;
    user-select: none;
  }
  .switch input {
    position: absolute;
    opacity: 0;
    pointer-events: none;
  }
  .switch .track {
    position: relative;
    width: 38px;
    height: 20px;
    border-radius: 10px;
    background: #b6bdc6;
    transition: background 0.2s;
  }
  .switch .track::after {
    content: '';
    position: absolute;
    top: 2px;
    left: 2px;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    background: #fff;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35);
    transition: transform 0.2s;
  }
  .switch input:checked + .track {
    background: #31a5fa;
  }
  .switch input:checked + .track::after {
    transform: translateX(18px);
  }
  .switch input:focus-visible + .track {
    outline: 2px solid #31a5fa;
    outline-offset: 2px;
  }
  :global(:root[data-theme="dark"]) .logos img {
    filter: drop-shadow(0 0 1px rgba(255, 255, 255, 0.95)) drop-shadow(0 0 3px rgba(255, 255, 255, 0.45));
  }
  .logos img {
    height: 56px;
    width: auto;
  }
  .logos img.marbec {
    height: 76px;
  }
  .gated { display: flex; flex-direction: column; transition: opacity 0.25s; }
  .locked { opacity: 0.4; filter: grayscale(1); cursor: not-allowed; }
  .start-hint { margin: 0.5rem 0; padding: 0.5rem 0.6rem; background: var(--card); border: 2px solid var(--flow-accent); font-size: 0.85rem; line-height: 1.3; }
  .start-hint.load-error { border-color: #e5484d; }
  .left { grid-area: left; min-height: 0; overflow-y: auto; overscroll-behavior: contain; display: flex; flex-direction: column; }
  .map-area {
    grid-area: map;
    min-width: 0;
    min-height: 0;
    overflow-y: auto;
    overscroll-behavior: contain;
  }
  .heatmap-area {
    grid-area: heatmap;
    min-width: 0;
  }
  .heatmap-area { transition: height 0.45s cubic-bezier(0.4, 0, 0.2, 1); position: relative; }
  .heatmap-area.collapsed { height: 0 !important; clip-path: inset(-1.2rem 0 0 0); }
  .heatmap-toggle {
    position: absolute;
    top: -1rem;
    left: 50%;
    transform: translateX(-50%);
    z-index: 5;
    width: 44px;
    height: 16px;
    padding: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: 8px 8px 0 0;
    background: rgba(128, 128, 128, 0.35);
    color: inherit;
    cursor: pointer;
  }
  .heatmap-toggle:hover { background: rgba(128, 128, 128, 0.6); }
  .heatmap-toggle svg { width: 12px; height: 12px; transition: transform 0.45s cubic-bezier(0.4, 0, 0.2, 1); }
  .section-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .history {
    display: flex;
    gap: 0.3rem;
  }
  .flow-card .history button {
    width: 32px;
    height: 28px;
    padding: 0;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .history svg {
    width: 17px;
    height: 17px;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .flow-card .history button:disabled {
    opacity: 0.35;
    cursor: default;
  }
  .period {
    margin-top: 0.6rem;
    font-size: 0.85rem;
    font-weight: bold;
  }

  button {
    padding: 0.4rem 0.8rem;
    border: none;
    background: var(--button);
    color: #fff;
    cursor: pointer;
    width: 100%;
  }
  .search {
    display: block;
    font-size: 0.85rem;
    margin-bottom: 0.5rem;
  }
  .dropdown-wrap {
    position: relative;
    margin-top: 0.3rem;
  }
  .combo {
    display: flex;
    align-items: stretch;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--panel);
    overflow: hidden;
  }
  .combo.open {
    border-color: #31a5fa;
    box-shadow: 0 0 0 3px rgba(49, 165, 250, 0.25);
  }
  .combo input {
    flex: 1;
    min-width: 0;
    border: none;
    outline: none;
    padding: 0.5rem 0.6rem;
    font-size: 0.85rem;
    background: none;
  }
  .combo .chevron {
    flex: none;
    width: auto;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 0 0.7rem;
    border: none;
    border-left: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
  }
  .dropdown {
    position: absolute;
    top: calc(100% + 2px);
    left: 0;
    right: 0;
    z-index: 10;
    margin: 0;
    padding: 0;
    list-style: none;
    max-height: 220px;
    overflow-y: auto;
    background: var(--panel);
    border-radius: 8px;
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.18);
  }
  .dropdown li + li {
    border-top: 1px solid var(--border-2);
  }
  .dropdown button {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.15rem;
    width: 100%;
    padding: 0.5rem 0.7rem;
    background: none;
    color: var(--text);
    text-align: left;
  }
  .dropdown button:hover {
    background: var(--hover);
  }
  .dropdown .name {
    font-size: 0.9rem;
  }
  .dropdown .name .rank {
    font-size: 0.8rem;
    color: var(--faint);
  }
  .dropdown .count {
    font-size: 0.75rem;
    color: var(--faint);
  }
  button.clear {
    margin-bottom: 0.5rem;
  }
  .compare { display: flex; flex-direction: column; gap: 6px; width: 100%; height: var(--stage-height); min-height: 100%; }
  .stage { position: relative; display: grid; grid-template-columns: repeat(var(--columns), minmax(0, 1fr)); grid-auto-rows: minmax(0, 1fr); gap: 6px; width: 100%; flex: 1 1 auto; min-height: 0; }
  .stage.scrolling { flex: none; grid-auto-rows: max(360px, 45vh); }
  .stage-actions { display: flex; flex: none; gap: 0.5rem; align-items: center; justify-content: center; flex-wrap: wrap; }
  .stage-actions button { width: auto; margin: 0; padding: 0.35rem 0.9rem; border: 1px solid var(--border); border-radius: 999px; background: var(--overlay-strong); color: var(--text); font-size: 0.85rem; cursor: pointer; }
  .stage-actions button:hover:not(:disabled) { border-color: #31a5fa; }
  .stage-actions button.stop-compare { border-color: #e5534b; color: #e5534b; }
  .stage-actions button:disabled { opacity: 0.5; cursor: default; }
  .arrange-notice { background: var(--overlay-strong); color: var(--text); padding: 0.3rem 0.7rem; border-radius: 999px; font-size: 0.8rem; }
  .remove-row { position: absolute; top: 10px; right: 10px; z-index: 10; width: auto; margin: 0; padding: 0.45rem 0.9rem; border: 1px solid var(--border); border-radius: 999px; background: var(--overlay-strong); color: var(--text); font-size: 0.85rem; cursor: pointer; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.12); }
  .remove-row:hover { border-color: #31a5fa; }
  .stage :global(.map-wrapper) { contain: none; min-height: 0; }
  .pane.pending { display: flex; align-items: center; justify-content: center; opacity: 0.5; font-size: 0.9rem; background: var(--card); }
  .pane.greyed { flex-direction: column; gap: 0.25rem; border: 1px dashed var(--border); text-align: center; filter: grayscale(1); opacity: 0.7; }
  .pane.greyed strong { font-size: 1.05rem; }
  .pane.greyed span { font-size: 0.8rem; }
  .pane.waiting { opacity: 0.4; filter: grayscale(1); }
  .pane.waiting.empty-slot { opacity: 0.75; }
  .pane { width: 100%; height: 100%; min-width: 0; min-height: 0; position: relative; }
  .pane.gone { display: none; }
  fieldset.rest { border: 0; padding: 0; margin: 0; min-width: 0; display: flex; flex-direction: column; gap: 0.3rem; }
  .fsec {
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }
  .fsec h3 {
    margin: 0;
    font-size: 0.68rem;
    font-weight: bold;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--faint);
  }
  .keys { white-space: nowrap; }
  .neighbor-settings {
    margin: 0 0 0 1.4rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    font-size: 0.8rem;
  }
  .neighbor-settings label { display: block; }
  .neighbor-settings input { width: 80%; display: block; }
  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex: none;
    margin-right: 0.4rem;
  }
  button.x {
    width: auto;
    padding: 0 0.5rem;
    background: none;
    color: var(--text);
    font-size: 1rem;
  }
  .export { display: flex; align-items: center; gap: 0.4rem; margin-top: 0.5rem; }
  .export span { color: var(--muted); font-size: 0.85rem; margin-right: auto; }
  .export .export-title { display: flex; align-items: center; gap: 0.2rem; font-size: 0.8rem; color: var(--muted); cursor: pointer; }
  .export button { padding: 0.25rem 0.7rem; cursor: pointer; }
  .export button:disabled { opacity: 0.5; cursor: default; }
  .tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--border); }
  .tabs button { flex: 1; padding: 0.35rem 0.2rem; border: 0; border-bottom: 3px solid transparent; background: none; color: var(--muted); font-size: 0.8rem; cursor: pointer; }
  .tabs button.on { color: var(--text); font-weight: bold; border-bottom-color: var(--flow-accent); }
  .toggles { display: flex; flex-direction: column; gap: 0.9rem; margin: 0.7rem 0; font-size: 0.82rem; }
  .toggle-row { display: flex; flex-direction: column; align-items: stretch; gap: 0.4rem; }
  .toggle-row .toggle-label { font-weight: bold; text-align: center; }
  .toggle-line { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 0.6rem; padding: 0.3rem 0.5rem; background: var(--card); border-radius: 8px; }
  .toggle-line > span:first-child { text-align: right; }
  .toggle-line > span { opacity: 0.55; }
  .toggle-line > span.on { opacity: 1; font-weight: bold; }
  .filters-head { display: flex; align-items: center; justify-content: space-between; }
  .left h2 { margin: 0.1rem 0 0.4rem; }
  .flow-card {
    margin-top: 0.5rem;
    padding: 0.55rem 0.6rem;
    background: var(--card);
    border: 2px solid var(--flow-accent);
    font-size: 0.82rem;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }
  .flow-step {
    display: flex;
    gap: 0.45rem;
    align-items: flex-start;
    line-height: 1.3;
  }
  .flow-items {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }
  .flow-items li {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }
  .flow-items .dot {
    flex: none;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #2ca25f;
  }
  .choices-head { display: flex; align-items: center; gap: 0.4rem; margin-top: 0.9rem; }
  .choices-head h4 { margin: 0; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--faint); }
  .choices-count { font-size: 0.7rem; border-radius: 9px; padding: 0 0.4rem; background: var(--panel); border: 1px solid var(--border); }
  .choices-empty { font-size: 0.8rem; color: var(--faint); padding: 0.4rem 0; }
  .choice-cards { list-style: none; margin: 0.4rem 0 0; padding: 0; display: flex; flex-direction: column; gap: 0.5rem; }
  .choice-card { border: 1px solid var(--border); border-radius: 10px; background: var(--panel); overflow: hidden; }
  .choice-card.active { border-color: #31a5fa; box-shadow: 0 0 0 1px #31a5fa; }
  .choice-top { display: flex; align-items: stretch; }
  .choice-card button { width: auto; background: none; color: var(--text); }
  .choice-card .choice-toggle { width: 100%; }
  .choice-main { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 0.1rem; padding: 0.6rem 0.75rem; text-align: left; }
  .choice-main:hover { background: rgba(127, 127, 127, 0.1); }
  .choice-name { font-size: 0.95rem; font-weight: 700; }
  .choice-meta { font-size: 0.78rem; color: var(--faint); }
  .choice-del { flex: none; padding: 0 0.8rem; font-size: 1.2rem; line-height: 1; }
  .choice-del:hover { color: #e5484d; }
  .choice-toggle { display: block; width: 100%; text-align: left; padding: 0.35rem 0.75rem; font-size: 0.75rem; border-top: 1px solid var(--border); color: var(--faint); }
  .choice-toggle:hover { background: rgba(127, 127, 127, 0.1); color: var(--text); }
  .choice-obs { list-style: none; margin: 0; padding: 0.3rem 0.75rem 0.5rem; max-height: 220px; overflow-y: auto; border-top: 1px solid var(--border); font-size: 0.78rem; }
  .choice-obs li { display: flex; gap: 0.6rem; padding: 0.12rem 0; }
  .obs-date { flex: none; font-variant-numeric: tabular-nums; }
  .choice-card .obs-del { flex: none; margin-left: auto; padding: 0 0.3rem; font-size: 1rem; line-height: 1; color: var(--faint); }
  .choice-card .obs-del:hover { color: #e5484d; }
  .obs-species { color: var(--faint); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sel-actions { display: flex; flex-direction: column; gap: 0.4rem; margin-top: 0.5rem; }
  .tools-row { display: flex; gap: 0.4rem; }
  .flow-card .tools-row button { flex: 1 1 0; width: auto; }
  .flow-card .tools-row button.all { width: auto; margin-top: 0; }
  .tools-row button.on { background: var(--flow-accent); color: #fff; }
  .sel-actions button.primary { background: var(--flow-accent); color: #fff; font-weight: 700; padding: 0.5rem; }
  .sel-actions button.link { background: none; color: var(--faint); font-size: 0.8rem; }
  .sel-actions button.link:hover { color: var(--text); }
  .flow-item-text em.first {
    font-style: normal;
    font-size: 0.7rem;
    color: var(--faint);
  }
  .flow-item-text {
    flex: 1;
    min-width: 0;
  }
  .flow-items button.x {
    flex: none;
    width: auto;
    padding: 0 0.4rem;
    background: none;
    color: var(--text);
    font-size: 1rem;
    line-height: 1;
  }
  .flow-card button.all {
    width: 100%;
    margin-top: 0.4rem;
  }
  .flow-card button.all:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .stop-all { margin-top: 0.4rem; padding: 0.2rem 0.6rem; font: inherit; font-size: 0.75rem; cursor: pointer; border: 1px solid var(--faint); border-radius: 6px; background: transparent; color: inherit; }
  .month-guide { display: flex; flex-direction: column; gap: 0.35rem; font-size: 0.82rem; padding: 0.5rem; border: 1px solid var(--border); border-radius: 8px; }
  .zone-pick { display: flex; flex-direction: column; gap: 0.25rem; font-size: 0.8rem; }
  .zone-pick select { width: 100%; }
  .zone-warning { color: #f0a030; opacity: 1 !important; }
  .month-guide > span { opacity: 0.8; }
  .split-months { display: flex; gap: 0.5rem; align-items: flex-start; padding: 0.4rem 0.5rem; background: var(--card); border-radius: 8px; font-size: 0.85rem; cursor: pointer; }
  .split-months input { margin-top: 0.2rem; }
  .split-months small { display: block; opacity: 0.7; font-size: 0.78rem; margin-top: 0.15rem; }
  .flow-hint {
    margin-top: 0.3rem;
    font-size: 0.7rem;
    color: var(--faint);
  }
  .flow-card kbd {
    margin-left: 0.4rem;
    padding: 0 0.3rem;
    border: 1px solid rgba(255, 255, 255, 0.6);
    border-radius: 3px;
    font-size: 0.7rem;
  }
  button.reset {
    margin-top: 0.6rem;
  }
  button:disabled {
    opacity: 0.4;
    cursor: default;
  }

  @media (max-width: 1000px) {
    .page {
      height: auto;
      overflow: visible;
      grid-template-rows: auto auto auto auto;
      grid-template-columns: 2fr 1fr;
      grid-template-areas:
        "header  header"
        "map     map"
        "heatmap heatmap"
        "left    left";
    }
    .map-area { height: 50vh; }
  }

  @media (max-width: 600px) {
    .page {
      height: auto;
      overflow: visible;
      grid-template-rows: auto auto auto auto;
      grid-template-columns: 1fr;
      grid-template-areas:
        "header"
        "map"
        "heatmap"
        "left";
    }
    .map-area { height: 60vh; }
  }
  .pane-failed { display:flex; flex-direction:column; align-items:center; justify-content:center; gap:8px; height:100%; min-height:160px; font-size:13px; opacity:.8 }
  .offline { position: fixed; top: 0; left: 50%; transform: translateX(-50%); z-index: 1000; padding: 6px 16px; border-radius: 0 0 8px 8px; background: #b3261e; color: #fff; font-size: 13px }
  .pane-empty { position: absolute; left: 50%; top: 66%; transform: translateX(-50%); z-index: 3; padding: 6px 14px; border-radius: 999px; background: #1c2837; color: #f1f5fa; font-weight: 600; font-size: 13px; pointer-events: none; white-space: nowrap }
</style>
