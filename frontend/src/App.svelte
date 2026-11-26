<script>
  import { onMount, untrack, tick } from 'svelte'
  import { API_URL } from './lib/config.js'
  import Carte from './lib/Carte.svelte'
  import Heatmap from './lib/Heatmap.svelte'
  import SideCard from './lib/SideCard.svelte'
  import OverlayCard from './lib/OverlayCard.svelte'
  import CompareBar from './lib/CompareBar.svelte'
  import { downloadText, downloadSvg, downloadPng, standalone, compose, withTitle } from './lib/exportMap.js'
  import { selectionColor, setDark, sideColor, duoColor, sideGradient } from './lib/colors.js'
  import AboutModal from './lib/AboutModal.svelte'
  import lirmmLogo from './assets/lirmm-logo.png'
  import marbecLogo from './assets/marbec-logo-transparent.png'

  const API = API_URL

  const ALL_OPTIONS = false
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December']

  let showHex = $state(false)
  let colorPoints = $state(false)
  let multiple = $state(false)
  let showTips = $state(false)
  let ringName = $derived(dark ? 'lavender' : 'indigo')
  let exporting = $state(false)
  let exportTitle = $state(true)
  let paneRefs = $state([])
  let exportError = $state('')
  // Un export pendant un calcul sortirait une carte incomplète
  let exportBusy = $derived(exporting || (paneMode ? (paneBusy.A || paneBusy.B || paneFetch.A || paneFetch.B) : (flowBusy || mapLoading)))
  // Texte écrit en haut de l'image exportée
  function exportTitleText() {
    if (paneMode) {
      return ['A', 'B'].map(side => `${side}: ${applied[side]?.label ?? 'none'}`).join('   |   ')
    }
    let flowmaps = ''
    if (flowAll) {
      flowmaps = `${flowAllCount} flowmaps`
    } else if (flowChainSize > 0) {
      flowmaps = flowChainSize > 1 ? `${flowChainSize} flowmaps` : '1 flowmap'
    }
    return [shownPeriod(), speciesSearch || 'All species', flowmaps].filter(Boolean).join(' · ')
  }

  // Première couleur de fond visible (la scène peut être transparente)
  function pageBackground() {
    for (const element of [document.querySelector('.stage'), document.body]) {
      const color = getComputedStyle(element).backgroundColor
      if (!/rgba\(.*, 0\)|transparent/.test(color)) return color
    }
    return '#fff'
  }

  // Comparaison : chaque côté exporte sa carte, puis on les assemble comme à l'écran
  function exportPanes() {
    const stage = document.querySelector('.stage').getBoundingClientRect()
    const panes = paneRefs.map((pane, k) => {
      const r = pane.exportMap(`p${k}-`)
      return {
        ...r,
        x: r.rect.left - stage.left,
        y: r.rect.top - stage.top,
        blend: compareMode === 'overlay' && k === 1 && !dark ? 'multiply' : '',
      }
    })
    const svg = compose({
      width: stage.width,
      height: stage.height,
      panes,
      background: pageBackground(),
      bar: compareMode === 'slider' ? divider * stage.width : null,
    })
    return { svg, width: stage.width, height: stage.height }
  }

  async function exportAs(format) {
    if (!carte || exportBusy) return
    exporting = true
    exportError = ''
    try {
      let svg, width, height
      if (paneMode) {
        ({ svg, width, height } = exportPanes())
      } else {
        const r = carte.exportMap()
        svg = standalone(r)
        width = r.width
        height = r.height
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
    } catch (e) {
      console.error(e)
      exportError = e?.message || 'The export failed'
    } finally {
      exporting = false
    }
  }

  let showFlowmaps = $state(true)
  // Zone de croisements (sélection spatio-temporelle) : choisie sur la heatmap des croisements
  let crossPick = $state(false)
  let crossZone = $state(null)
  $effect(() => { if (!showCrossHeat) { crossZone = null; crossPick = false } })
  const zoneText = z => [
    `Crossing zone: lat ${z.lat}, lon ${z.lon} (radius ${z.radius_km} km)`,
    `Date: ${z.date_mean ?? 'n/a'} (from ${z.date_min ?? 'n/a'} to ${z.date_max ?? 'n/a'})`,
    `${z.crossings} crossings between ${z.flowmaps} flowmaps`,
  ].join('\n')
  async function copyZone() {
    try { await navigator.clipboard.writeText(JSON.stringify({ ...crossZone, chainKey: undefined }, null, 2)) } catch { /* presse-papiers indisponible */ }
  }
  function zoneCsv() {
    const z = crossZone
    const head = ['record', 'species', 'observation_date', 'crossing_date', 'days_before_observation', 'crossings', 'zone_lat', 'zone_lon', 'zone_radius_km', 'zone_date_mean']
    const cell = v => `"${String(v ?? '').replace(/"/g, '""')}"`
    const rows = z.items.map(i => [i.record, i.species, i.observation_date, i.crossing_date, i.days_before_observation, i.crossings, z.lat, z.lon, z.radius_km, z.date_mean].map(cell).join(','))
    downloadText([head.join(','), ...rows].join('\n'), `meduses-crossing-zone-${z.date_mean ?? 'zone'}.csv`, 'text/csv')
  }
  // Usage actif (onglets du panneau) : changer d'onglet remplace l'affichage en cours
  let usage = $state('explore')
  function switchUsage(u) {
    if (u === usage) return
    if (flowChainSize > 0 || flowAll) carte.exitFlowmap()
    lassoMode = false
    highlightMode = false
    editing = false
    compare = u === 'compare'
    usage = u
  }
  let showArrivals = $state(false)
  let showFlowNeighbors = $state(true)

  // Thème sombre : mémorisé dans le navigateur (si le stockage est bloqué, on reste en clair)
  let dark = $state((() => { try { return localStorage.getItem('meduses-theme') === 'dark' } catch { return false } })())
  $effect(() => {
    setDark(dark)
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    try { localStorage.setItem('meduses-theme', dark ? 'dark' : 'light') } catch {}
  })
  let showCrossings = $state(false)
  let showCrossHeat = $state(false)
  let crossMin = $state(2)
  let monoFlows = $state(false)
  // Regroupement en un seul flowmap : toujours appliqué dès qu'on affiche plus d'une observation (plus de case à cocher)
  let mergeFlows = $state(true)
  let flowRadius = $state(20)
  let flowWindow = $state(2)
  // Les curseurs rayon / fenêtre ne déclenchent le calcul qu'au relâchement : en glissant on ne change que l'affichage
  let radiusShown = $state(flowRadius)
  let windowShown = $state(flowWindow)
  $effect(() => { radiusShown = flowRadius })
  $effect(() => { windowShown = flowWindow })
  let carte
  let flowList = $state([])
  let flowTotal = $state(0)
  let flowAll = $state(false)
  const MAX_ALL = 300
  let flowBusy = $state(false)
  let flowAllCount = $state(0)
  let flowProgress = $state(0)
  let flowNotice = $state('')
  let flowAllKind = $state('month')
  let mapLoading = $state(false)
  let mapBlocked = $state(false) // chargement long : la carte est voilée, la heatmap aussi est bloquée
  let editing = $state(false)
  let choiceModified = $state(false)
  let choiceList = $state([])
  // cartes de choix dépliées (numéro du choix -> vrai) ; on les referme quand la liste change
  let openChoices = $state({})
  let lastChoiceCount = -1
  $effect(() => {
    const n = choiceList.length
    if (n !== lastChoiceCount) { if (lastChoiceCount !== -1) openChoices = {}; lastChoiceCount = n }
  })
  const choiceEntries = i => {
    choiceList // se met à jour quand les choix changent
    return (carte?.getChoiceEntries(i) ?? []).slice().sort((a, b) => String(a.date ?? '').localeCompare(String(b.date ?? '')))
  }
  let activeChoice = $state(-1)
  let flowChainSize = $derived(flowList.length)
  let candidateCount = $state(0)
  let voisins = $state(false)

  // Dès qu'une période est choisie dans la heatmap, le mode voisins disparaît (et se désactive)
  $effect(() => {
    if (selections.length > 0) voisins = false
  })
  let radius = $state(50)
  let windowDays = $state(30)
  let focus = $state(null)
  let stationName = $state('')
  let stationDates = $state([])
  let refDate = $state(null)

  let speciesList = $state([])
  let speciesSearch = $state('')
  let periodChosen = $derived(selections.length > 0 || flowChainSize > 0 || flowAll || choiceList.length > 0 || compare)
  let unlocked = $derived(species !== '' && periodChosen)
  let species = $derived(speciesList.find(s => s.name === speciesSearch)?.id ?? '')
  $effect(() => { if (species && carte) carte.applySpecies(species) })
  let showSpeciesDropdown = $state(false)
  let filteredSpecies = $derived(
    speciesSearch === ''
      ? speciesList
      : speciesList.filter(s => s.name.toLowerCase().includes(speciesSearch.toLowerCase()))
  )

  function selectSpecies(s) {
    speciesSearch = s.name
    showSpeciesDropdown = false
  }

  function onSpeciesBlur() {
    setTimeout(() => { showSpeciesDropdown = false }, 150)
  }

  let yearFirst = $state(0)
  let yearLast = $state(0)
  let yearsLoaded = $state(false)

  let selections = $state([])

  // Comparaison de deux choix de flowmaps : la carte est coupée par une barre, un choix de chaque côté
  let compare = $state(false)
  // Slider et overlay mis en pause : seul le côte à côte est proposé (le code reste, il suffit de remettre les deux boutons radio)
  let compareMode = $state('side')
  let overlayColors = $state('scale')
  let lassoMode = $state(false)
  let highlightMode = $state(false)
  const newSide = () => ({ mode: 'flows', version: 'v3', source: 'period', sel: [], species: '', neighbors: false, radius: 20, window: 2, arrivals: false, crossings: false, crossMin: 2, heat: false, mono: false })
  let draft = $state({ A: newSide(), B: newSide() })
  let applied = $state({ A: null, B: null })
  let paneMode = $derived(compare)
  let divider = $state(0.5)
  const draftKey = d => JSON.stringify(d)
  let dirty = $derived({
    A: applied.A?.key !== draftKey(draft.A),
    B: applied.B?.key !== draftKey(draft.B),
  })
  let paneBusy = $state({ A: false, B: false })
  let overlayLegend = $derived(!(paneMode && compareMode === 'overlay') ? null : ['A', 'B'].map(side => {
    const a = applied[side]
    const duo = overlayColors === 'duo'
    const flows = a?.mode !== 'points'
    return {
      side,
      label: a?.label ?? 'not shown yet',
      color: duo ? duoColor(side) : sideColor(side),
      dot: duo || !flows,
      gradient: !duo && flows && a ? sideGradient(side) : null,
    }
  }))
  let paneMarks = $derived(!paneMode ? [] : ['A', 'B'].flatMap(side => {
    if (draft[side].source !== 'period' && draft[side].mode !== 'points') return []
    const list = draft[side].sel.length > 0 ? draft[side].sel : [{ y1: yearFirst, y2: yearLast, m1: 1, m2: 12 }]
    return list.map(r => ({ ...r, color: sideColor(side), label: side }))
  }))
  let paneFetch = $state({ A: false, B: false })
  let paneNotice = $state({ A: '', B: '' })
  // Côté dont la heatmap règle la période (la lettre et la couleur du cadre le rappellent)
  let editSide = $state('A')
  const rangesOf = list => list.map(r => `${r.y1}-${r.y2}:${r.m1}-${r.m2}`).join(',')
  // Zoom et déplacement partagés entre les deux cartes côte à côte (chacune écoute l'autre)
  let syncA = $state(null)
  let syncB = $state(null)
  let leftChoice = $state(-1)
  let rightChoice = $state(-1)
  let view = $state(null)

  let leftEl
  let mapEl
  let heatmapEl
  let leftReachesHeatmap = $state(false)
  // Heatmap repliée : la carte récupère toute la hauteur
  let heatmapHidden = $state(false)
  // Pendant l'animation de repli/dépli on ne remesure pas (sinon la hauteur cible change en route et la carte est redessinée plusieurs fois)
  let heatmapAnimating = false
  let animTimer = 0
  function toggleHeatmap() {
    heatmapAnimating = true
    heatmapHidden = !heatmapHidden
    clearTimeout(animTimer)
    animTimer = setTimeout(() => { heatmapAnimating = false; measureLeft() }, 500)
  }

  function measureLeft() {
    if (!leftEl || !mapEl || !heatmapEl) return
    if (heatmapAnimating) return
    if (heatmapHidden) { leftReachesHeatmap = false; return }
    const last = leftEl.lastElementChild
    const svg = heatmapEl.querySelector('svg:not(.chev)')
    if (!last || !svg) return
    const content = last.getBoundingClientRect().bottom - leftEl.getBoundingClientRect().top
    const svgHeight = svg.getBoundingClientRect().height
    const fullHeight = svgHeight * mapEl.clientWidth / heatmapEl.clientWidth
    const wrap = svg.parentElement
    const heatmapHeight = wrap.getBoundingClientRect().height - svgHeight + fullHeight
    // On fige la hauteur de la rangée à celle de la heatmap pleine largeur : la rétrécir ne touche plus à la taille de la carte
    heatmapEl.style.height = `${heatmapHeight}px`
    const gap = parseFloat(getComputedStyle(leftEl.parentElement).rowGap) || 0
    const mapHeight = leftEl.clientHeight - gap - heatmapHeight
    leftReachesHeatmap = content > mapHeight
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

  // Versions des graphes disponibles (un sélecteur apparaît dans les fiches de comparaison s'il y en a plusieurs)
  let graphVersions = $state(['v3'])

  onMount(async () => {
    try { graphVersions = await (await fetch(`${API}/flowmap-versions`)).json() } catch { /* on reste sur la v3 */ }
    const response = await fetch(`${API}/years`)
    const years = await response.json()
    yearFirst = years.min
    yearLast = years.max
    yearsLoaded = true

    const speciesResponse = await fetch(`${API}/species`)
    speciesList = await speciesResponse.json()
  })

  let yearMin = $derived(selections.length ? Math.min(...selections.map(r => r.y1)) : yearFirst)
  let yearMax = $derived(selections.length ? Math.max(...selections.map(r => r.y2)) : yearLast)
  let monthMin = $derived(selections.length ? Math.min(...selections.map(r => r.m1)) : 1)
  let monthMax = $derived(selections.length ? Math.max(...selections.map(r => r.m2)) : 12)

  let ranges = $derived(rangesOf(selections))

  let colorMode = $derived(
    yearMin !== yearMax ? 'year' : (monthMin !== monthMax ? 'month' : null)
  )
  let colorBy = $derived(
    multiple ? (selections.length > 0 ? 'selection' : null) : (colorPoints ? colorMode : null)
  )

  let colorValues = $derived.by(() => {
    if (colorBy === null || colorBy === 'selection') return []
    const values = []
    const from = colorBy === 'year' ? yearMin : monthMin
    const to = colorBy === 'year' ? yearMax : monthMax
    for (let v = from; v <= to; v++) {
      const inside = selections.length === 0 || selections.some(r =>
        colorBy === 'year' ? (v >= r.y1 && v <= r.y2) : (v >= r.m1 && v <= r.m2))
      if (inside) values.push(v)
    }
    return values
  })

  let mapZoomed = $state(false)
  let canReset = $derived(
    compare || selections.length > 0 || speciesSearch !== '' || flowChainSize > 0 || flowAll || mapZoomed || choiceList.length > 0 ||
    showHex || colorPoints || multiple || showTips || showArrivals || !showFlowNeighbors || showCrossings || showCrossHeat ||
    monoFlows || voisins || crossMin !== 2 || flowRadius !== 20 || flowWindow !== 2 || radius !== 50 || windowDays !== 30
  )

  // Remet TOUT à zéro : période, espèce, toutes les cases et curseurs, flowmaps affichés et vue de la carte
  function resetAll() {
    if (flowChainSize > 0 || flowAll) carte.exitFlowmap()
    carte.clearChoices()
    compare = false
    compareMode = 'side'
    highlightMode = false
    overlayColors = 'scale'
    lassoMode = false
    leftChoice = -1
    rightChoice = -1
    selections = []
    speciesSearch = ''
    showSpeciesDropdown = false
    showHex = false
    colorPoints = false
    multiple = false
    showTips = false
    showFlowmaps = true
    usage = 'explore'
    showArrivals = false
    showFlowNeighbors = true
    showCrossings = false
    showCrossHeat = false
    monoFlows = false
    mergeFlows = true
    crossMin = 2
    flowRadius = 20
    flowWindow = 2
    voisins = false
    radius = 50
    windowDays = 30
    focus = null
    refDate = null
    carte.resetView()
  }

  function reset() {
    selections = []
  }

  function removeSelection(index) {
    selections = selections.filter((r, i) => i !== index)
  }

  const choiceText = i => choiceList[i] ? `${choiceList[i].name} · ${choiceList[i].period} · ${choiceList[i].count}` : ''
  let sideLabels = $derived([choiceText(leftChoice), choiceText(rightChoice)])

  const showToken = { A: 0, B: 0 }
  async function showSide(side) {
    const token = ++showToken[side] // un résultat qui arrive après une action plus récente est ignoré
    const d = structuredClone($state.snapshot(draft[side]))
    paneNotice[side] = ''
    let entries
    let label
    if (d.mode === 'points') {
      // Côté « neutre » : seulement les stations de la période et de l'espèce, sans flowmaps
      applied[side] = { source: null, mode: 'points', label: `${periodText(d.sel)} · ${speciesLabel(d.species)}`, ranges: rangesOf(d.sel), speciesId: d.species, key: draftKey(d), o: { ...d } }
      return
    }
    if (d.source === 'period') {
      paneFetch[side] = true
      try {
        const response = await fetch(`${API}/flowmaps?ranges=${rangesOf(d.sel)}&species=${d.species}&version=${d.version}`)
        if (!response.ok) throw new Error('flowmaps request failed')
        const items = await response.json()
        if (token !== showToken[side] || !paneMode) return
        if (items.length === 0) { paneNotice[side] = 'No flowmap for this period and species'; return }
        if (items.length > MAX_ALL) { paneNotice[side] = `${items.length} flowmaps: too many (max ${MAX_ALL}), narrow the period`; return }
        entries = items.map(i => ({ record: i.record, id: i.id, date: i.date, species: i.species, anchor: { lat: i.lat, lon: i.lon }, offset: 0 }))
        label = `${periodText(d.sel)} · ${speciesLabel(d.species)}${graphVersions.length > 1 ? ' · ' + d.version : ''} · ${entries.length}`
      } catch {
        if (token === showToken[side]) paneNotice[side] = 'Could not load the flowmaps'
        return
      } finally {
        if (token === showToken[side]) paneFetch[side] = false
      }
    } else {
      const i = +d.source.slice(1)
      entries = carte.getChoiceEntries(i)
      if (!entries || entries.length === 0) { paneNotice[side] = 'This choice has no flowmap'; return }
      label = choiceText(i) + (graphVersions.length > 1 ? ' · ' + d.version : '')
    }
    applied[side] = { source: { entries }, mode: 'flows', label, ranges: rangesOf(d.sel), speciesId: d.species, key: draftKey(d), o: { ...d } }
  }

  const liveToken = { A: 0, B: 0 }
  const liveTimer = {}
  function liveCheck(side, d) {
    clearTimeout(liveTimer[side])
    const token = ++liveToken[side]
    // Les côtés ne se règlent plus par période (seulement par choix enregistré) : plus de vérification du nombre de flowmaps
    if (true || d.mode !== 'flows' || d.source !== 'period') { paneNotice[side] = ''; return }
    liveTimer[side] = setTimeout(async () => {
      try {
        const response = await fetch(`${API}/flowmaps?ranges=${d.ranges}&species=${d.species}&version=${d.version}`)
        if (!response.ok || token !== liveToken[side]) return
        const n = (await response.json()).length
        if (token !== liveToken[side]) return
        paneNotice[side] = n === 0 ? 'No flowmap for this period and species'
          : n > MAX_ALL ? `${n} flowmaps: too many (max ${MAX_ALL}), narrow the period` : ''
      } catch { /* on garde le message actuel */ }
    }, 250)
  }
  $effect(() => {
    if (!paneMode) return
    for (const side of ['A', 'B']) {
      const d = draft[side]
      const snap = { mode: d.mode, source: d.source, version: d.version, species: d.species, ranges: rangesOf(d.sel) }
      untrack(() => liveCheck(side, snap))
    }
  })

  // Reprend la période et l'espèce d'un côté pour l'autre (il reste à cliquer sur Show de l'autre côté)
  function useForOther(from) {
    const to = from === 'A' ? 'B' : 'A'
    draft[to].source = 'period'
    draft[to].sel = draft[from].sel.map(r => ({ ...r }))
    draft[to].species = draft[from].species
  }

  const periodText = list => list.length > 0 ? list.map(selectionLabel).join(' + ') : `${yearFirst} – ${yearLast}`
  const speciesLabel = id => speciesList.find(s => s.id === id)?.name ?? 'All species'

  let paneInit = false
  $effect(() => {
    if (!paneMode) {
      if (paneInit) {
        paneInit = false
        applied = { A: null, B: null }
        syncA = null
        syncB = null
      }
      return
    }
    if (paneInit) return
    untrack(() => {
      paneInit = true
      const base = { neighbors: showFlowNeighbors, radius: flowRadius, window: flowWindow, arrivals: showArrivals, crossings: showCrossings, crossMin, heat: showCrossHeat, mono: monoFlows }
      const period = { sel: selections.map(r => ({ ...r })), species }
      draft = { A: { ...newSide(), ...base, ...period }, B: { ...newSide(), ...base, ...period, sel: period.sel.map(r => ({ ...r })) } }
      editSide = 'A'
      // Rien n'est affiché tant qu'un choix n'est pas sélectionné de chaque côté (la carte est grisée, le menu au centre)
    })
  })

  // Superposition : les réglages communs (voisins, analyses) sont ceux de A, recopiés sur B
  $effect(() => {
    if (!(paneMode && compareMode === 'overlay')) return
    const { neighbors, radius, window, arrivals, heat, mode } = draft.A // lus ici pour que l'effet les suive
    untrack(() => {
      const b = draft.B
      b.mode = mode; b.neighbors = neighbors; b.radius = radius; b.window = window
      b.arrivals = arrivals; b.heat = heat; b.crossings = false; b.mono = false
      draft.A.crossings = false; draft.A.mono = false
    })
  })

  async function compareVersions() {
    if (flowChainSize !== 1 || graphVersions.length < 2) return
    carte.saveChoice(false)
    await tick()
    const source = `c${choiceList.length - 1}`
    switchUsage('compare')
    compareMode = 'side'
    await tick()
    await tick()
    for (let i = 0; i < 200 && (paneFetch.A || paneFetch.B); i++) await new Promise(r => setTimeout(r, 50))
    for (const [side, version] of [['A', graphVersions[0]], ['B', graphVersions[graphVersions.length - 1]]]) {
      draft[side].source = source
      draft[side].version = version
    }
    showSide('A')
    showSide('B')
  }

  function swapSides() {
    const t = leftChoice
    leftChoice = rightChoice
    rightChoice = t
    if (paneMode) {
      const loading = { A: paneFetch.A, B: paneFetch.B }
      showToken.A++; showToken.B++ // un « Show » en cours ne doit pas atterrir du mauvais côté
      paneFetch = { A: false, B: false }
      draft = { A: draft.B, B: draft.A }
      applied = { A: applied.B, B: applied.A }
      paneNotice = { A: paneNotice.B, B: paneNotice.A }
      // Le chargement annulé n'est pas perdu : sa fiche est passée de l'autre côté, on l'y relance
      if (loading.B) showSide('A')
      if (loading.A) showSide('B')
    }
  }

  // Entrer en comparaison : on part des deux premiers choix (le choix affiché à gauche) ; la quitter n'efface rien
  $effect(() => {
    if (!compare) return
    untrack(() => {
      if (choiceList.length === 0) return
      if (leftChoice < 0 || leftChoice >= choiceList.length) leftChoice = activeChoice >= 0 ? activeChoice : 0
      if (rightChoice < 0 || rightChoice >= choiceList.length || rightChoice === leftChoice) {
        rightChoice = choiceList.findIndex((c, i) => i !== leftChoice)
      }
    })
  })

  // Un choix supprimé décale les numéros : on vérifie que ceux qu'on compare existent encore
  $effect(() => {
    const n = choiceList.length
    untrack(() => {
      if (leftChoice >= n) leftChoice = -1
      if (rightChoice >= n) rightChoice = -1
      for (const side of ['A', 'B']) if (draft[side].source.startsWith('c') && +draft[side].source.slice(1) >= n) draft[side].source = 'period'
    })
  })

  // La comparaison est indépendante des flowmaps ; seul le mode « voisins » (stations) l'exclut
  $effect(() => {
    if (voisins) compare = false
  })

  function selectionLabel(r) {
    let years = `${r.y1} – ${r.y2}`
    if (r.y1 === r.y2) years = `${r.y1}`
    if (r.m1 === 1 && r.m2 === 12) return years
    if (r.m1 === r.m2) return `${MONTHS[r.m1 - 1]} ${years}`
    return `${MONTHS[r.m1 - 1]} – ${MONTHS[r.m2 - 1]} ${years}`
  }

  // Période du flowmap affiché : celle du choix mémorisé qu'on regarde, sinon celle de la heatmap
  function shownPeriod() {
    return activeChoice >= 0 && choiceList[activeChoice] ? choiceList[activeChoice].period : periodLabel()
  }

  function periodLabel() {
    if (selections.length === 0) return `${yearFirst} – ${yearLast}`
    if (selections.length === 1) return selectionLabel(selections[0])
    return `${selections.length} selections`
  }

  $effect(() => {
    if (!voisins) focus = null
  })

  $effect(() => {
    species
    refDate = null
    stationDates = []
    if (focus !== null) loadDates(focus.id)
  })

  async function loadDates(id) {
    const response = await fetch(`${API}/station/${id}/dates?species=${species}`)
    const data = await response.json()
    if (focus === null || focus.id !== id) return
    stationName = data.station_id
    stationDates = data.dates
    refDate = data.dates.length > 0 ? data.dates[0].date : null
  }
</script>

{#snippet compareSections()}
        <!-- Comparaison : un choix de chaque côté de la barre -->
        <section class="fsec">
          <h3>Compare</h3>
          <div class="modes" role="radiogroup" aria-label="Comparison mode">
            <!-- en pause : Slider et Overlay
            <label><input type="radio" name="cmode" value="slider" bind:group={compareMode} /> Slider</label>
            <label><input type="radio" name="cmode" value="overlay" bind:group={compareMode} /> Overlay</label>
            -->
            <label><input type="radio" name="cmode" value="side" bind:group={compareMode} /> Side by side</label>
          </div>
          {#if compareMode === 'overlay'}
            <div class="modes" role="radiogroup" aria-label="Overlay colors">
              <span class="edit-label">Colors</span>
              <label><input type="radio" name="ocol" value="scale" bind:group={overlayColors} /> Time scale</label>
              <label><input type="radio" name="ocol" value="duo" bind:group={overlayColors} /> Two colors</label>
            </div>
          {/if}
          {#if compareMode !== 'overlay'}
            <button type="button" onclick={swapSides}>⇄ Swap left and right</button>
          {/if}
        </section>
        <section class="fsec">
          <div class="flow-hint">
            {compareMode === 'overlay'
              ? (overlayColors === 'duo'
                  ? 'Both sides are drawn on the whole map: A in blue, B in orange. Set both in the card on the map, then press Show.'
                  : 'Both sides are drawn on the whole map: flows go from blue (A) or green (B) at the start to white at the end; stations are one color per side. Set both in the card on the map, then press Show.')
              : compareMode === 'side'
                ? 'Two maps that zoom and move together. Set each side in its card on the map (the heatmap sets the period of the highlighted side: just click its card), then press Show.'
                : 'Set each side in its card on the map (the heatmap sets the period of the highlighted side: just click its card), then press Show. Drag the bar (or use ← → on it) to compare.'}
          </div>
        </section>
{/snippet}

{#snippet neighborOptions()}
          <div class="neighbor-settings">
            <label>Search radius: {radiusShown} km
              <input type="range" min="5" max="100" step="5" value={radiusShown}
                oninput={e => radiusShown = +e.currentTarget.value} onchange={e => flowRadius = +e.currentTarget.value} />
            </label>
            <label>Date window: ± {windowShown} days
              <input type="range" min="1" max="5" value={windowShown}
                oninput={e => windowShown = +e.currentTarget.value} onchange={e => flowWindow = +e.currentTarget.value} />
            </label>
          </div>
{/snippet}

{#snippet displayOptions()}
          <!-- en pause : densité des arrivées
          <label class="check">
            <input type="checkbox" bind:checked={showArrivals} />
            Show arrival density
          </label>
          -->
          <!-- en pause : affichage des croisements sur les flowmaps
          <label class="check">
            <input type="checkbox" bind:checked={showCrossings} />
            Show flowmap crossings
          </label>
          {#if showCrossings}
            <label class="sub-range">Min. {crossMin} flowmaps crossing
              <input type="range" min="2" max="10" bind:value={crossMin} />
            </label>
          {/if}
          -->
          <!-- remplacé par l'interrupteur Vue (Flowmap / Heatmap)
          <label class="check">
            <input type="checkbox" bind:checked={showCrossHeat} />
            Show crossings heatmap
          </label>
          -->
          <!-- en pause : flowmaps d'une seule couleur
          <label class="check">
            <input type="checkbox" bind:checked={monoFlows} />
            Single-color flowmaps
          </label>
          -->
          <!-- remplacé : le regroupement est toujours appliqué dès que plus d'une observation est affichée
          <label class="check" title="Replace the displayed flowmaps with ONE graph computed from all their trajectories, grouped with the search radius and the date window set under Neighbors (the first time can take a while)">
            <input type="checkbox" bind:checked={mergeFlows} />
            Merge into one flowmap
          </label>
          -->
{/snippet}

<div class="page">
  <header>
    <h1>Jellyfish Dynamics</h1>
    <div class="logos">
      <AboutModal />
      <img src={lirmmLogo} alt="LIRMM" />
      <img src={marbecLogo} alt="MARBEC" class="marbec" />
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
    {#if !species}
      <div class="start-hint">① Start by choosing a species: the next steps unlock afterwards.</div>
    {:else if !periodChosen}
      <div class="start-hint">② Now choose a period in the heatmap at the bottom (click a month, or drag over several): everything else unlocks afterwards.</div>
    {/if}
    <!-- Tout le reste est grisé et bloqué tant qu'aucune espèce n'est choisie -->
    <div class="gated" class:locked={!unlocked} inert={!unlocked}>

    {#if ALL_OPTIONS}
    <label class="check first">
      <input type="checkbox" bind:checked={showHex} />
      Show hexagons
    </label>
    <label class="check" class:disabled={colorMode === null || multiple}>
      <input type="checkbox" bind:checked={colorPoints} disabled={colorMode === null || multiple} />
      Color points by {colorMode === 'month' ? 'month' : 'year'}
    </label>
    {/if}
    <div class="toggles">
      <div class="toggle-row" title="Flowmaps, or the heatmap of their crossings">
        <span class="toggle-label">View</span>
        <div class="toggle-line"><span class:on={!showCrossHeat}>Flowmap</span>
        <label class="switch"><input type="checkbox" bind:checked={showCrossHeat} aria-label="View: flowmap or crossings heatmap" /><span class="track"></span></label>
        <span class:on={showCrossHeat}>Heatmap</span></div>
      </div>
      <div class="toggle-row" title="Show the points of all the observations of the selection, and their neighbors (in orange)">
        <span class="toggle-label">Observations</span>
        <div class="toggle-line"><span class:on={showFlowNeighbors}>Show</span>
        <label class="switch"><input type="checkbox" bind:checked={() => !showFlowNeighbors, v => showFlowNeighbors = !v} aria-label="Observations: show or hide" /><span class="track"></span></label>
        <span class:on={!showFlowNeighbors}>Hide</span></div>
      </div>
      {@render neighborOptions()}
      {#if showFlowNeighbors && usage !== 'compare' && (flowChainSize > 0 || flowAll)}
        <div class="flow-hint">
          {#if candidateCount > 0}
            {candidateCount} neighbors (orange): click one to add it to the selection.
          {:else if mapLoading}
            Searching neighbors…
          {:else}
            No neighbor found: widen the radius or the window.
          {/if}
        </div>
      {/if}
    </div>
    <div class="tabs" role="tablist" aria-label="Usage">
      <button type="button" role="tab" aria-selected={usage === 'explore'} class:on={usage === 'explore'} onclick={() => switchUsage('explore')}
        title="Pick flowmaps: one, a whole month or a lasso selection, with analyses">Select</button>
      <!-- en pause : onglet Neighbors (remplacé par l'interrupteur Observations)
      <button type="button" role="tab" aria-selected={usage === 'chain'} class:on={usage === 'chain'} onclick={() => switchUsage('chain')}
        title="Click a flowmap and chain its nearest neighbors">Neighbors</button>
      -->
      <button type="button" role="tab" aria-selected={usage === 'compare'} class:on={usage === 'compare'} onclick={() => switchUsage('compare')}
        title="Compare two views: slider, overlay or side by side">Compare</button>
    </div>
    {#if showFlowmaps && !voisins}
      <div class="flow-card">
       <fieldset class="rest">
        <!-- 1. Sélection : ce qui est affiché, les choix mémorisés -->
        <section class="fsec">
          <h3>Selection</h3>
          {#if flowAll}
            <!-- phrase "Computing flowmaps… / N flowmaps displayed…" retirée : les flowmaps sont regroupés en un seul
            <div class="flow-step"><span>
              {flowBusy ? `Computing flowmaps… ${flowProgress} / ${flowAllCount}` : `${flowAllCount} flowmaps displayed (${shownPeriod()}).`}
              {flowAllKind === 'lasso' ? ' Click a selected station to remove it.' : ` Click a station to keep only one.`}
            </span></div>
            -->
          {:else if flowChainSize === 0}
            <div class="flow-step"><span>{showFlowNeighbors ? `Click a station on the map` : 'Set Observations to Show, then click a station'}, or use the lasso to pick several.</span></div>
            <div class="tools-row">
              <button type="button" class="all" disabled={flowTotal === 0 || flowTotal > MAX_ALL}
                title={flowTotal > MAX_ALL ? `Select a shorter period in the heatmap (max ${MAX_ALL})` : ''}
                onclick={() => carte.showAll()}>
                Show all {flowTotal}
              </button>
              <button type="button" class:on={lassoMode} onclick={() => { lassoMode = !lassoMode; if (lassoMode) crossPick = false }}
                title="Click, then draw a loop on the map around the stations to select (Shift + drag also works)">{lassoMode ? '✎ Drawing… (Esc)' : '✎ Lasso'}</button>
            </div>
            {#if flowTotal > MAX_ALL}
              <div class="flow-hint">Too many: click a month in the heatmap to narrow down (max {MAX_ALL}).</div>
            {/if}
          {:else if !(activeChoice >= 0 && !choiceModified)}
            <!-- liste des obs de la sélection en cours : seulement tant qu'elle n'est pas enregistrée (sinon elle est dans la carte du choix) -->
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

          <!-- anciennes puces de choix, remplacées par les cartes ci-dessous
          {#if choiceList.length > 0 || flowChainSize > 0 || flowAll}
            <div class="choices">
              {#each choiceList as c, i}
                <span class="chip-choice" class:active={activeChoice === i}>
                  <button type="button" class="pick" title="Show this choice ({c.count} flowmaps, period: {c.period})" onclick={() => carte.showChoice(i)}>{c.name} · {c.period} · {c.count}</button>
                  <button type="button" class="x" title="Delete this choice" onclick={() => carte.removeChoice(i)}>×</button>
                </span>
              {/each}
            </div>
          {/if}
          -->
          <!-- Actions : peu de boutons, le principal en premier
          (anciens boutons, en pause : Save as a choice / Edit selection / + New selection / Exit all flowmaps / Reset choice / Lasso)
          {#if flowChainSize > 0 || flowAll}
            <div class="choice-actions">
              <button type="button" onclick={() => carte.saveChoice(false)}>Save as a choice</button>
              <button type="button" class:on={editing} onclick={() => carte.toggleEdit()}
                title="Show the available points to add or remove flowmaps">{editing ? 'Done editing' : 'Edit selection'}</button>
              {#if activeChoice >= 0 && choiceModified}
                <button type="button" onclick={() => carte.saveChoice(true)}>Update this choice</button>
                <button type="button" onclick={() => carte.revertChoice()} title="Undo the changes and go back to the saved choice">Reset choice</button>
              {/if}
              <button type="button" onclick={() => carte.exitFlowmap()} title="Leave this display (your saved choices stay) to pick a new selection">+ New selection</button>
              {#if graphVersions.length > 1 && flowChainSize === 1 && !flowAll}
                <button type="button" onclick={compareVersions}
                  title="Save this flowmap as a choice and show it in {graphVersions[0]} (left) and {graphVersions[graphVersions.length - 1]} (right) with the slider">Compare versions</button>
              {/if}
            </div>
            {#if editing}
              <div class="flow-hint">Editing: the available points are shown. Click a station to add its flowmap (or remove it if it is already selected), <b class="keys">Shift + drag</b> adds several.</div>
            {/if}
            <button type="button" class="exit" onclick={() => carte.exitFlowmap()}>
              {flowAll || flowChainSize > 1 ? 'Exit all flowmaps' : 'Exit flowmap'} <kbd>Esc</kbd>
            </button>
          {/if}
            {#if true}
            <button type="button" class="lasso-btn" class:on={lassoMode} onclick={() => { lassoMode = !lassoMode; if (lassoMode) crossPick = false }}
              title="Click, then draw a loop on the map around the stations to select (Shift + drag also works)">
              {lassoMode ? '✎ Draw on the map… (click or Esc to cancel)' : '✎ Lasso'}
            </button>
            {/if}
          -->
          {#if flowChainSize > 0 || flowAll}
            <div class="sel-actions">
              {#if activeChoice >= 0 && choiceModified}
                <button type="button" class="primary" onclick={() => carte.saveChoice(true)}>Update this choice</button>
                <button type="button" onclick={() => carte.saveChoice(false)}>Save as a new choice</button>
              {:else if activeChoice < 0}
                <button type="button" class="primary" onclick={() => carte.saveChoice(false)}>Save as a choice</button>
              {/if}
              <!-- phrase "✓ Saved in your choices" retirée (inutile) -->
              <div class="tools-row">
                <button type="button" class:on={editing} onclick={() => carte.toggleEdit()}
                  title="Show the available points to add or remove flowmaps">{editing ? 'Done editing' : 'Edit selection'}</button>
                <button type="button" class:on={lassoMode} onclick={() => { lassoMode = !lassoMode; if (lassoMode) crossPick = false }}
                  title="Click, then draw a loop on the map around the stations to add (Shift + drag also works)">{lassoMode ? '✎ Drawing… (Esc)' : '✎ Lasso'}</button>
              </div>
              {#if graphVersions.length > 1 && flowChainSize === 1 && !flowAll}
                <button type="button" onclick={compareVersions}
                  title="Save this flowmap as a choice and show it in {graphVersions[0]} (left) and {graphVersions[graphVersions.length - 1]} (right) with the slider">Compare versions</button>
              {/if}
              <button type="button" class="link" onclick={() => carte.exitFlowmap()} title="Leave this display (your saved choices stay) and start a new selection">Start a new selection <kbd>Esc</kbd></button>
            </div>
            {#if editing}
              <div class="flow-hint">Editing: click a station to add its flowmap (or remove it if it is already selected), <b class="keys">Shift + drag</b> adds several.</div>
            {/if}
          {/if}
          <!-- Choix enregistrés : une carte par choix, avec la liste de toutes ses observations -->
          <div class="choices-head">
            <h4>My choices</h4>
            {#if choiceList.length > 0}<span class="choices-count">{choiceList.length}</span>{/if}
          </div>
          {#if choiceList.length === 0}
            <div class="choices-empty">No saved choice yet. Pick stations on the map, then press “Save as a choice”.</div>
          {:else}
            <ul class="choice-cards">
              {#each choiceList as c, i}
                <li class="choice-card" class:active={activeChoice === i}>
                  <div class="choice-top">
                    <button type="button" class="choice-main" title="Show this choice on the map" onclick={() => carte.showChoice(i)}>
                      <span class="choice-name">{c.name}</span>
                      <span class="choice-meta">{c.period} · {c.count} obs</span>
                    </button>
                    <button type="button" class="choice-del" title="Delete this choice" aria-label="Delete {c.name}" onclick={() => carte.removeChoice(i)}>×</button>
                  </div>
                  <button type="button" class="choice-toggle" aria-expanded={!!openChoices[i]} onclick={() => openChoices[i] = !openChoices[i]}>
                    {openChoices[i] ? '▾ Hide these observations' : '▸ See these observations'}
                  </button>
                  {#if openChoices[i]}
                    <ul class="choice-obs">
                      {#each choiceEntries(i) as e}
                        <li>
                          <span class="obs-date">{e.date ?? 'No date'}</span><span class="obs-species">{e.species}</span>
                          <button type="button" class="obs-del" title="Remove this obs from {c.name}" aria-label="Remove obs {e.date ?? ''} from {c.name}" onclick={() => carte.removeChoiceEntry(i, e.record)}>×</button>
                        </li>
                      {/each}
                    </ul>
                  {/if}
                </li>
              {/each}
            </ul>
          {/if}
          {#if flowNotice}<div class="flow-hint">{flowNotice}</div>{/if}
        </section>

        <!-- 2. Voisins : les flowmaps qu'on peut enchaîner -->
        <!-- en pause : section Neighbors (l'indication est affichée sous l'interrupteur Observations)
        {#if usage === 'chain'}
        <section class="fsec">
          <h3>Neighbors</h3>
          {#if showFlowNeighbors}
            <div class="flow-hint">
              {#if flowChainSize === 0 && !flowAll}
                Show a flowmap to see its neighbors.
              {:else if candidateCount > 0}
                {candidateCount} neighbors (orange): click one to add it to the selection.
              {:else if mapLoading}
                Searching neighbors…
              {:else}
                No neighbor found: widen the radius or the window.
              {/if}
            </div>
          {/if}
        </section>
        {/if}
        -->

        <!-- section Display entière en pause (zone de croisements, mise en évidence…)
        {#if true}
        <section class="fsec">
           titre "Display" et options d'affichage en pause
          <h3>Display</h3>
          {@render displayOptions()}
          
          {#if showCrossHeat}
            <div class="cross-zone">
              {#if flowChainSize + (flowAll ? flowAllCount : 0) < 2}
                <div class="flow-hint">Show at least two flowmaps to select a crossing zone.</div>
              {:else}
                <div class="zone-actions">
                  <button type="button" onclick={() => { crossPick = false; carte.findCrossMax() }}
                    title="Select the zone with the most crossings (weighted by edge weights) on the whole map">Find maximum</button>
                  <button type="button" class:on={crossPick} onclick={() => { crossPick = !crossPick; if (crossPick) lassoMode = false }}
                    title="Click on the map: the zone snaps to the strongest crossing nearby">{crossPick ? 'Click on the map…' : 'Pick on the map'}</button>
                </div>
                {#if crossZone}
                  <div class="zone-info">
                    <b>Lat {crossZone.lat}, lon {crossZone.lon}</b> · radius {crossZone.radius_km} km<br />
                    Date: <b>{crossZone.date_mean ?? 'n/a'}</b>{' '}{#if crossZone.date_min && crossZone.date_min !== crossZone.date_max} ({crossZone.date_min} → {crossZone.date_max}){/if}<br />
                    {crossZone.crossings} crossings · {crossZone.flowmaps} flowmaps
                  </div>
                  <div class="zone-actions">
                    <button type="button" onclick={copyZone} title="Copy the zone (coordinates, dates, flowmaps) as JSON">Copy</button>
                    <button type="button" onclick={zoneCsv} title="Download the flowmaps crossing here, with their dates">CSV</button>
                    <button type="button" onclick={() => crossZone = null}>Clear</button>
                  </div>
                {:else}
                  <div class="flow-hint">Click on the map to pick a zone, or find the maximum automatically.</div>
                {/if}
              {/if}
            </div>
          {/if}
           mise en évidence d'une flowmap : en pause (highlightMode reste à false)
          <label class="check" title="With several flowmaps shown, click a station with a {dark ? 'white' : 'black'} ring to highlight that flowmap and draw its crossings with the others on it">
            <input type="checkbox" bind:checked={highlightMode} />
            Highlight one flowmap
          </label>
          {#if highlightMode}
            <div class="flow-hint">
              Click a station with a {dark ? 'white' : 'black'} ring (the stations of the displayed flowmaps): its flowmap keeps its colors while the others turn almost transparent,
              and the places where it crosses them are drawn on it, colored by how many flowmaps overlap. Click on the sea, or untick the box, to clear.
            </div>
          {/if}
          
        </section>
        -->
       </fieldset>
      </div>
    {/if}
    <!-- en pause : menu propre à l'onglet Compare (le menu de Select reste affiché dans tous les onglets)
    {#if usage === 'compare'}
      <div class="flow-card">
        {@render compareSections()}
      </div>
    {/if}
    -->
    {#if ALL_OPTIONS}
    <label class="check">
      <input type="checkbox" bind:checked={showTips} />
      Show map tooltips
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={multiple} />
      Add multiple selections
    </label>
    {#if selections.length === 0}
      <label class="check">
        <input type="checkbox" bind:checked={voisins} />
        Show neighbors
      </label>
    {/if}
    {/if}
    {#if voisins}
      <div class="neighbor">
        <label>Radius: {radius} km
          <input type="range" min="5" max="300" step="5" bind:value={radius} />
        </label>
        <label>Window: ± {windowDays} days
          <input type="range" min="1" max="90" bind:value={windowDays} />
        </label>
        {#if focus}
          <div>Station: {stationName}</div>
          {#if stationDates.length === 0}
            <div>No dates for this station</div>
          {:else}
            <select bind:value={refDate}>
              {#each stationDates as d}
                <option value={d.date}>{d.date} ({d.count} obs.)</option>
              {/each}
            </select>
          {/if}
          <button onclick={() => focus = null}>Exit neighbors</button>
        {:else}
          <div>Click a point on the map</div>
        {/if}
      </div>
    {/if}
    {#if selections.length > 1 || (multiple && selections.length > 0)}
      <ul class="chips">
        {#each selections as r, i}
          <li>
            {#if multiple}<i class="dot" style="background: {selectionColor(i)}"></i>{/if}
            <span class="text">{selectionLabel(r)}</span>
            <button class="x" onclick={() => removeSelection(i)} title="Remove">×</button>
          </li>
        {/each}
      </ul>
    {/if}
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
    {#if paneMode}
      <div class="stage" class:stack={compareMode !== 'side'}>
        {#each ['A', 'B'] as side, k (side)}
          <div class="pane" class:waiting={draft[side].source === 'period'} style={(compareMode === 'overlay' && k === 1 && !dark ? 'mix-blend-mode: multiply;' : '') + (compareMode === 'slider' && k === 1 ? 'pointer-events: none' : '')}>
            <Carte bind:this={paneRefs[k]} {dark} source={applied[side]?.source ?? null} title={applied[side]?.label ?? ''} legendSide={k === 0 ? 'left' : 'right'}
              clipLeft={compareMode === 'slider' && k === 1 ? divider * 100 : null} legendRows={compareMode === 'overlay' && k === 0 ? overlayLegend : null} legendHidden={compareMode === 'overlay' && k === 1} graphVersion={applied[side]?.o.version ?? 'v3'} sideTint={compareMode === 'overlay' ? side : ''} {overlayColors} overlayTop={compareMode === 'overlay' && k === 1}
              readonly showFlowmaps={applied[side]?.mode !== 'points'} species={applied[side]?.speciesId ?? ''} ranges={applied[side]?.ranges ?? ''} bind:loading={paneBusy[side]}
              showArrivals={showArrivals} showCrossings={showCrossings}
              showCrossHeat={showCrossHeat} crossMin={crossMin} monoFlows={monoFlows}
              showFlowNeighbors={showFlowNeighbors} flowRadius={flowRadius} flowWindow={flowWindow}
              syncTransform={k === 0 ? syncB : syncA} onzoomed={t => { if (k === 0) syncA = t; else syncB = t }} />
          </div>
        {/each}
        {#if compareMode === 'slider'}<CompareBar bind:divider />{/if}
        {#if compareMode === 'overlay'}
          <OverlayCard bind:draftA={draft.A} bind:draftB={draft.B} {speciesList} periodA={periodText(draft.A.sel)} periodB={periodText(draft.B.sel)}
            advanced={ALL_OPTIONS} versions={graphVersions} colorA={overlayColors === 'duo' ? duoColor('A') : sideColor('A')} colorB={overlayColors === 'duo' ? duoColor('B') : sideColor('B')}
            {editSide} onedit={s => editSide = s} onswap={swapSides} dirty={dirty.A || dirty.B}
            busy={paneBusy.A || paneBusy.B || paneFetch.A || paneFetch.B} notices={[paneNotice.A, paneNotice.B]}
            onshow={() => { showSide('A'); showSide('B') }} />
        {:else}
        {#each ['A', 'B'] as side, k (side)}
          <SideCard centered={draft[side].source === 'period'} advanced={ALL_OPTIONS} versions={graphVersions} {side} where={compareMode === 'slider' ? (k === 0 ? 'left of the bar' : 'right of the bar') : (k === 0 ? 'left map' : 'right map')}
            bind:draft={draft[side]} choices={choiceList} speciesList={speciesList} periodLabel={periodText(draft[side].sel)}
            color={sideColor(side)} active={editSide === side} onactivate={() => editSide = side} onuse={() => useForOther(side)} notice={paneNotice[side]}
            dirty={dirty[side]} busy={paneBusy[side] || paneFetch[side]} onshow={() => showSide(side)} />
        {/each}
        {/if}
      </div>
    {/if}
    <div class="pane" class:gone={paneMode}>
    <Carte {dark} compare={false} {compareMode} bind:lassoMode bind:crossPick bind:crossZone {highlightMode} {leftChoice} {rightChoice} {sideLabels} bind:this={carte} bind:view bind:focus bind:flowList bind:candidateCount bind:flowTotal bind:flowAll bind:flowBusy bind:flowProgress bind:flowAllCount bind:flowAllKind bind:choiceList bind:activeChoice bind:zoomed={mapZoomed} bind:loading={mapLoading} bind:blocked={mapBlocked} bind:editing bind:choiceModified bind:flowNotice neighborMode={voisins} {radius} {windowDays} {refDate} {species}
      {showHex} {showFlowmaps} {showArrivals} {showFlowNeighbors} {showCrossings} {showCrossHeat} {crossMin} {monoFlows} {mergeFlows} {flowRadius} {flowWindow} {showTips} {colorBy} {colorValues} {ranges} selectionLabels={selections.map(selectionLabel)} />
    </div>
  </main>

  <section class="heatmap-area" bind:this={heatmapEl} class:collapsed={heatmapHidden}>
    <button class="heatmap-toggle" onclick={toggleHeatmap}
      title={heatmapHidden ? 'Show the crossings heatmap' : 'Hide the heatmap to give more room to the map'}
      aria-label={heatmapHidden ? 'Show the heatmap' : 'Hide the heatmap'} aria-expanded={!heatmapHidden}>
      <svg class="chev" width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d={heatmapHidden ? 'M2 9l5-5 5 5' : 'M2 5l5 5 5-5'} fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>
    <!-- Seule la heatmap est bloquée (jamais la flèche pour la replier) -->
    <div class:locked={!species || mapBlocked || paneMode} inert={!species || mapBlocked || paneMode}>
    {#if yearsLoaded}
      <Heatmap {dark} {view} {species} {yearFirst} {yearLast}
        {selections} {multiple} marks={paneMarks}
        onselect={list => { selections = list }} />
    {/if}
    </div>
  </section>
</div>

<style>
  .page {
    display: grid;
    height: 100vh;
    height: 100dvh; /* Safari : 100vh dépasse sous la barre d'outils */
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
  /* Interrupteur « Dark mode » */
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
    background: #ff7f66;
  }
  .switch input:checked + .track::after {
    transform: translateX(18px);
  }
  .switch input:focus-visible + .track {
    outline: 2px solid #6b8afd;
    outline-offset: 2px;
  }
  /* Logos sans fond en thème sombre : un fin halo clair garde lisibles les contours et les textes foncés */
  :global(:root[data-theme="dark"]) .logos img {
    filter: drop-shadow(0 0 1px rgba(255, 255, 255, 0.95)) drop-shadow(0 0 3px rgba(255, 255, 255, 0.45));
  }
  .logos img {
    height: 56px;
    width: auto;
  }
  /* Le rond du logo MARBEC (≈ 65 % de la hauteur de l'image) doit avoir le diamètre de l'hexagone LIRMM
     (≈ 89 % de la hauteur de son image, soit 50 px) : 50 / 0,65 ≈ 76 px */
  .logos img.marbec {
    height: 76px;
  }
  .gated { display: flex; flex-direction: column; transition: opacity 0.25s; }
  .locked { opacity: 0.4; filter: grayscale(1); cursor: not-allowed; }
  .start-hint { margin: 0.5rem 0; padding: 0.5rem 0.6rem; background: var(--card); border-left: 3px solid var(--flow-accent); font-size: 0.85rem; line-height: 1.3; }
  .left { grid-area: left; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; }
  .map-area {
    grid-area: map;
    min-width: 0;
    min-height: 0;
  }
  .heatmap-area {
    grid-area: heatmap;
    min-width: 0;
  }
  /* Repli animé : la hauteur glisse jusqu'à 0 (la carte suit, ligne « 1fr »), la heatmap reste montée pendant l'animation */
  .heatmap-area { transition: height 0.45s cubic-bezier(0.4, 0, 0.2, 1); position: relative; }
  /* Rogne la heatmap qui rétrécit, mais laisse dépasser la languette au-dessus */
  .heatmap-area.collapsed { height: 0 !important; clip-path: inset(-1.2rem 0 0 0); }
  /* Languette centrée entre la carte et la heatmap (absolue : ne déplace rien) */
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
    border-color: #6b8afd;
    box-shadow: 0 0 0 3px rgba(107, 138, 253, 0.25);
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
  .check {
    display: block;
    margin-top: 0.5rem;
    cursor: pointer;
  }
  /* Bloc « flowmaps » : trois sections (sélection, voisins, affichage) séparées par un filet */
  .stage { position: relative; display: grid; grid-template-columns: 1fr 1fr; gap: 6px; width: 100%; height: 100%; }
  .stage.stack { display: block; }
  .stage.stack .pane { position: absolute; inset: 0; }
  /* Cartes empilées : sans « contain », la légende de la carte du dessous peut passer au-dessus de la barre et de l'autre carte */
  .stage :global(.map-wrapper) { contain: none; }
  .pane.waiting { opacity: 0.4; filter: grayscale(1); }
  .pane { width: 100%; height: 100%; min-width: 0; min-height: 0; position: relative; }
  .pane.gone { display: none; }
  .modes { display: flex; flex-wrap: wrap; gap: 0.3rem 0.9rem; font-size: 0.8rem; }
  fieldset.rest { border: 0; padding: 0; margin: 0; min-width: 0; display: flex; flex-direction: column; gap: 0.3rem; }
  .edit-label { color: var(--faint); font-size: 0.7rem; text-transform: uppercase; letter-spacing: 0.05em; }
  .modes .edit-label { flex-basis: 100%; margin-bottom: -0.1rem; }
  .modes label { display: flex; align-items: center; gap: 0.25rem; cursor: pointer; }
  .cmp-pick { display: block; font-size: 0.8rem; }
  .cmp-pick select { width: 100%; margin-top: 0.15rem; }
  .lasso-btn.on { background: var(--flow-accent); color: #fff; }
  .cross-zone { display: flex; flex-direction: column; gap: 0.4rem; margin: 0.2rem 0 0.5rem; padding-left: 0.4rem; border-left: 2px solid #d6249f; }
  .zone-actions { display: flex; gap: 0.4rem; flex-wrap: wrap; }
  .zone-actions button { flex: 1; padding: 0.3rem 0.5rem; }
  .zone-actions button.on { background: #d6249f; color: #fff; }
  .zone-info { font-size: 0.82rem; line-height: 1.4; }
  .fsec {
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }
  .fsec + .fsec {
    margin-top: 0.3rem;
    padding-top: 0.55rem;
    border-top: 1px solid var(--border);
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
  .fsec .check { margin-top: 0; font-size: 0.85rem; }
  .neighbor-settings {
    margin: 0 0 0 1.4rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    font-size: 0.8rem;
  }
  .neighbor-settings label { display: block; }
  .neighbor-settings input { width: 80%; display: block; }
  .sub-range { display: block; margin-left: 1.4rem; font-size: 0.8rem; }
  .sub-range input { width: 80%; display: block; }
  .check.sub { margin-left: 1.2rem; font-size: 0.9em; }
  .check.first {
    margin-top: 0;
  }
  .check.disabled {
    opacity: 0.4;
    cursor: default;
  }
  .neighbor {
    margin-top: 0.6rem;
    font-size: 0.85rem;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }
  .neighbor input,
  .neighbor select {
    width: 100%;
  }
  .chips {
    list-style: none;
    padding: 0;
    margin: 0.6rem 0 0;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
  }
  .chips li {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.2rem 0.2rem 0.2rem 0.5rem;
    background: var(--hover);
  }
  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex: none;
    margin-right: 0.4rem;
  }
  .chips .text {
    flex: 1;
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
    border-left: 3px solid var(--flow-accent);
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
  .flow-step .num {
    flex: none;
    width: 1.1rem;
    height: 1.1rem;
    border-radius: 50%;
    background: var(--flow-accent);
    color: #fff;
    font-size: 0.7rem;
    font-weight: bold;
    display: flex;
    align-items: center;
    justify-content: center;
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
  .choices {
    display: flex;
    flex-wrap: wrap;
    gap: 0.3rem;
  }
  .chip-choice {
    display: inline-flex;
    align-items: center;
    border: 1px solid var(--border);
    border-radius: 14px;
    background: var(--panel);
    overflow: hidden;
  }
  .chip-choice.active {
    border-color: #ff7f66;
    box-shadow: 0 0 0 1px #ff7f66;
  }
  .chip-choice button {
    width: auto;
    background: none;
    color: var(--text);
    padding: 0.15rem 0.5rem;
    font-size: 0.75rem;
  }
  .chip-choice button.x {
    padding: 0.15rem 0.4rem 0.15rem 0;
    font-size: 0.9rem;
    line-height: 1;
  }
  .choices-head { display: flex; align-items: center; gap: 0.4rem; margin-top: 0.9rem; }
  .choices-head h4 { margin: 0; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--faint); }
  .choices-count { font-size: 0.7rem; border-radius: 9px; padding: 0 0.4rem; background: var(--panel); border: 1px solid var(--border); }
  .choices-empty { font-size: 0.8rem; color: var(--faint); padding: 0.4rem 0; }
  .choice-cards { list-style: none; margin: 0.4rem 0 0; padding: 0; display: flex; flex-direction: column; gap: 0.5rem; }
  .choice-card { border: 1px solid var(--border); border-radius: 10px; background: var(--panel); overflow: hidden; }
  .choice-card.active { border-color: #ff7f66; box-shadow: 0 0 0 1px #ff7f66; }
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
  .saved-note { font-size: 0.8rem; color: var(--faint); text-align: center; padding: 0.2rem 0; }
  .choice-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.3rem;
  }
  .choice-actions button.on {
    background: var(--flow-accent);
    color: #fff;
  }
  .choice-actions button {
    flex: 1 1 auto;
    width: auto;
    white-space: nowrap;
    font-size: 0.75rem;
    padding: 0.25rem 0.5rem;
  }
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
  .flow-sliders {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.5rem;
  }
  .flow-card label {
    display: block;
    font-size: 0.75rem;
  }
  .flow-card input[type="range"] {
    width: 100%;
  }
  .flow-card button.all {
    width: 100%;
    margin-top: 0.4rem;
  }
  .flow-card button.all:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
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
</style>