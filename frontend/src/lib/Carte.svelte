<script module>
  const coastCache = new Map()
</script>

<script>
  import { onMount, untrack } from 'svelte'
  import { API_URL } from './config.js'
  import * as d3 from 'd3'
  import { feature, mesh } from 'topojson-client'
  import { SvgContext, buildParts } from './exportMap.js'
  import { loadChoices, saveChoices, loadChoicesSpecies, saveChoicesSpecies, choiceName, sortChoices } from './carte/choices.js'
  import { alignStart, scaleMerged } from './carte/flowAlign.js'
  import { findCrossings, edgeKey, overlapRuns } from './carte/crossings.js'
  import { flowLengthPx, dashFor, dashText, curveSamples, addRun, widthKey, widthOf } from './carte/flowDraw.js'
  import { drawCrossHeat, drawArrivalShapes } from './carte/density.js'
  import { findPeak, kmBetween, buildCrossZone } from './carte/crossZone.js'
  import worldTopo from 'world-atlas/countries-10m.json'
  import coastUrl from '../assets/med-coast.json?url'
  import {
    MAP, setDark, sideColor, duoColor, sideTimeColor, sideGradient, FLOW_AVAILABLE, FLOW_AVAILABLE_HALO, FADED_POINT, POINT_STROKE, REF_STROKE, FLOWMAP_STROKE, selectionColor, gapColor,
    pointColorizer, arrivalColor, arrivalGradient, crossingColor, crossingGradient, crossingHeatGradient, FLOW_MONO, FLOW_NEUTRAL, flowTimeColor, flowGradient, candidateColor, candidateGradient, countGradient, categoryGradient, gapGradient, countColorScale
  } from './colors.js'

  const API = API_URL
  const BOUNDS = { type: 'MultiPoint', coordinates: [[-10, 28], [41, 48.5]] }
  const RADIUS = 2.6
  const RADIUS_MAX = 9
  const STROKE = 0.5

  let {
    showHex = false,
    showFlowmaps = false,
    showArrivals = false,
    compare = false,
    compareMode = 'overlay',
    overlayColors = 'scale',
    sideTint = '',
    overlayTop = false,
    clipLeft = null,
    highlightMode = false,
    legendRows = null,
    legendHidden = false,
    graphVersion = 'v3',
    lassoMode = $bindable(false),
    crossPick = $bindable(false),
    crossZone = $bindable(null),
    source = null,
    legendSide = '',
    syncTransform = null,
    onzoomed = null,
    readonly = false,
    title = '',
    leftChoice = -1,
    rightChoice = -1,
    sideLabels = ['', ''],
    showFlowNeighbors = false,
    dark = false,
    showCrossings = false,
    showCrossHeat = false,
    crossMin = 2,
    monoFlows = false,
    mergeFlows = false,
    flowRadius = 20,
    flowWindow = 7,
    showTips = false,
    colorBy = null,
    colorValues = [],
    selectionLabels = [],
    ranges = '',
    view = $bindable(null),
    species = '',
    neighborMode = false,
    radius = 50,
    windowDays = 30,
    refDate = null,
    focus = $bindable(null),
    flowList = $bindable([]),
    candidateCount = $bindable(0),
    flowTotal = $bindable(0),
    flowAll = $bindable(false),
    flowBusy = $bindable(false),
    flowProgress = $bindable(0),
    flowAllCount = $bindable(0),
    choiceList = $bindable([]),
    activeChoice = $bindable(-1),
    zoomed = $bindable(false),
    loading = $bindable(false),
    blocked = $bindable(false),
    editing = $bindable(false),
    choiceModified = $bindable(false),
    flowAllKind = $bindable('month'),
    flowNotice = $bindable(''),
  } = $props()

  // Actions appelées depuis le panneau de gauche (App.svelte)
  export function exitFlowmap() { clearFlowmap() }
  export function removeLast() { removeLastFlowmap() }
  export function removeOne(record) { removeFlowmap(record) }
  export function saveChoice(overwrite = false) { storeChoice(overwrite) }
  export function revertChoice() {
    if (activeChoice >= 0) displayChoice(activeChoice, editing)
  }
  export function toggleEdit() {
    if (flowChain.length === 0) return
    editing = !editing
    flowMenu = null
    drawPoints()
  }
  export function showChoice(i) { displayChoice(i) }
  export function removeChoice(i) { deleteChoice(i) }
  // Retire une observation d'un choix enregistré (le choix disparaît s'il ne lui en reste aucune)
  export function removeChoiceEntry(i, record) {
    const c = choices[i]
    if (!c) return
    c.entries = c.entries.filter(e => e.record !== record)
    if (c.entries.length === 0) { deleteChoice(i); return }
    const active = choices[activeChoice]
    sortChoices(choices)
    activeChoice = active ? choices.indexOf(active) : -1
    syncChoices()
    saveChoices(choices)
    if (activeChoice >= 0 && choices[activeChoice] === c) displayChoice(activeChoice) // le choix affiché est rechargé sans cette observation
  }
  export function clearChoices() { choices = []; syncChoices(); activeChoice = -1; saveChoices(choices) }
  // Appelé quand une espèce est choisie : mêmes choix gardés si c'est l'espèce d'avant, sinon on repart de zéro
  export function applySpecies(id) {
    const before = loadChoicesSpecies()
    if (choices.length > 0 && before && before !== id) clearChoices()
    if (choices.length > 0) saveChoicesSpecies(id)
  }
  export function showAll() { showAllFlowmaps() }
  // Entrées (flowmaps) d'un choix enregistré : sert à alimenter les cartes de la comparaison
  export function getChoiceEntries(i) { return choices[i] ? choices[i].entries.map(e => ({ ...e })) : null }
  export function exportMap(prefix = '') {
    const rect = svgEl.getBoundingClientRect()
    const sc = new SvgContext()
    paintPoints(sc, 1)
    const land = detailShown && coastDetail ? coastDetail : coastBase
    return {
      width: rect.width,
      height: rect.height,
      rect,
      ...buildParts({
        svgEl, analysisSvgEl, flowPaths: flowsToSvg(), crossPaths: crossToSvg(), wrapperEl: svgEl.parentElement, width: rect.width, height: rect.height, prefix,
        sea: getComputedStyle(svgEl.parentElement).backgroundColor,
        matrix: [scale * transform.k, offX + scale * transform.x, offY + scale * transform.y],
        land: path(land),
        borders: path(mesh(worldTopo, worldTopo.objects.countries, (a, b) => a !== b)),
        mapStyle: MAP,
        points: sc.out.join(''),
        transparent: overlayTop, // carte du dessus d'une superposition : pas de mer ni de terres
        clipLeft,
      }),
    }
  }
  export function resetView() { svg.transition().duration(400).call(zoom.transform, d3.zoomIdentity) }
  export const MAX_ALL_FLOWMAPS = 300

  const FLOW_CLICK_RADIUS = 22
  const FLOW_NEAR_MISS_RADIUS = 40
  let flowByStation = new Map()
  // Tous les flowmaps (toutes périodes, espèce choisie) : un voisin peut avoir son flowmap hors de la période affichée
  let flowByStationAll = new Map()
  let allListSpecies = null
  let flowRecord = null
  let hoveredStation = null
  let flowMenu = $state(null)

  let flowChain = []
  let chainStations = new Set()
  let chainToken = 0

  // Stations qui pourraient correspondre au flowmap affiché (numéro de station -> poids du flux)
  let candidates = new Map()
  let candidateRequest = 0
  let candidateTimer

  const candidateCache = new Map()

  function getCandidates(record) {
    const url = `${API}/flowmap/${record}/candidates?radius=${flowRadius}&window=${flowWindow}&species=${species}&version=${graphVersion}`
    let promise = candidateCache.get(url)
    if (!promise) {
      promise = fetch(url).then(r => r.json())
      promise.catch(() => candidateCache.delete(url))
      candidateCache.set(url, promise)
      if (candidateCache.size > 3000) candidateCache.delete(candidateCache.keys().next().value)
    }
    return promise
  }

  async function loadCandidates() {
    pending++; dataLoads++
    try { await loadCandidatesNow() } finally { pending--; dataLoads-- }
  }

  // Comparaison (curseur ou superposition) : les voisins de chaque côté, d'après les flowmaps de son choix
  let sideCandidates = { A: [], B: [] }

  async function loadSideCandidates(myRequest) {
    const next = { A: [], B: [] }
    if (showFlowNeighbors) {
      for (const side of ['A', 'B']) {
        const chain = sideChains[side]
        const own = new Set(chain.map(e => e.id))
        const lists = await Promise.all(chain.map(e => getCandidates(e.record)))
        await ensureAllList()
        if (myRequest !== candidateRequest) return
        const merged = new Map()
        for (const list of lists) {
          for (const c of list) {
            if (own.has(c.id)) continue // une station déjà dans le choix n'est pas un voisin
            if (!hasFlowmap(c)) continue // pas de flowmap : rien à afficher en cliquant
            const found = merged.get(c.id)
            if (!found || c.weight > found.weight) merged.set(c.id, { weight: c.weight, lat: c.lat, lon: c.lon })
          }
        }
        next[side] = [...merged.values()]
      }
    }
    sideCandidates = next
    candidateCount = next.A.length + next.B.length
    drawPoints()
  }

  async function loadCandidatesNow() {
    const myRequest = ++candidateRequest
    if (compare) {
      await loadSideCandidates(myRequest)
      return
    }
    if (flowChain.length === 0 || !showFlowNeighbors) {
      candidates = new Map()
      candidateCount = 0
      drawPoints()
      return
    }
    const chain = [...flowChain]
    const lists = await Promise.all(chain.map(entry => getCandidates(entry.record)))
    await ensureAllList()
    if (myRequest !== candidateRequest) return

    const merged = new Map()
    lists.forEach((list, i) => {
      for (const c of list) {
        // Une station déjà sélectionnée (affichée) n'est plus proposée comme voisin
        if (chainStations.has(c.id)) continue
        if (!hasFlowmap(c)) continue // pas de flowmap : rien à afficher en cliquant
        const match = { ...c, parentOffset: chain[i].offset }
        if (!merged.has(c.id)) merged.set(c.id, { weight: c.weight, lat: c.lat, lon: c.lon, matches: [] })
        const found = merged.get(c.id)
        found.weight = Math.max(found.weight, c.weight)
        found.matches.push(match)
      }
    })
    candidates = merged
    candidateCount = merged.size
    drawPoints()
  }

  // Les curseurs envoient beaucoup de valeurs : on attend un court instant avant de recalculer
  function scheduleCandidates() {
    clearTimeout(candidateTimer)
    candidateTimer = setTimeout(loadCandidates, 250)
  }
  let flowShown = $state(false)
  // Observations « Hide » : on ne voit que les stations dont un flowmap est affiché (donc aucune avant d'en afficher un)
  let hideObs = $derived(showFlowmaps && !neighborMode && !compare && !readonly && !showFlowNeighbors)
  // Les analyses (croisements, arrivées…) sont visibles sur une sélection affichée, ou de chaque côté du curseur
  let analysisShown = $derived(flowShown)
  let flowMaxTime = $state(0)
  let maxCount = $state(0)

  async function loadFlowList() {
    pending++; dataLoads++
    try { await loadFlowListNow() } finally { pending--; dataLoads-- }
  }

  // Tous les flowmaps (toutes périodes) de l'espèce choisie, par station
  async function ensureAllList() {
    if (allListSpecies === species) return
    const everything = await (await fetch(`${API}/flowmaps?ranges=&species=${species}&version=${graphVersion}`)).json()
    flowByStationAll = new Map()
    for (const f of everything) {
      if (!flowByStationAll.has(f.id)) flowByStationAll.set(f.id, [])
      flowByStationAll.get(f.id).push(f)
    }
    allListSpecies = species
  }

  const hasFlowmap = c => (flowByStationAll.get(c.id) ?? []).some(f => f.date && (c.dates ?? []).includes(f.date))

  async function loadFlowListNow() {
    await ensureAllList()
    const response = await fetch(`${API}/flowmaps?ranges=${ranges}&species=${species}&version=${graphVersion}`)
    const list = await response.json()
    flowByStation = new Map()
    flowTotal = list.length
    for (const f of list) {
      if (!flowByStation.has(f.id)) flowByStation.set(f.id, [])
      flowByStation.get(f.id).push(f)
    }
    // Le flowmap affiché n'existe peut-être plus avec ces filtres
    const stillThere = [...flowByStation.values()].some(list => list.some(f => f.record === flowRecord))
    if (activeChoice >= 0 || readonly) { /* inchangé */ }
    else if (flowAll && flowAllKind === 'month') showAllFlowmaps()
    else if (flowAll || !stillThere) clearFlowmap()
    flowMenu = null
    drawPoints()
  }

  // Affiche d'un coup tous les flowmaps de la période choisie dans la heatmap (chacun avec sa propre échelle de temps)
  async function showAllFlowmaps(items = [...flowByStation.values()].flat(), kind = 'month') {
    if (items.length === 0 || items.length > MAX_ALL_FLOWMAPS) return
    flowMenu = null
    const hadDisplay = flowChain.length > 0
    resetChain()
    // Sélection entièrement différente : l'ancien affichage disparaît tout de suite
    if (hadDisplay) blankDisplay()
    const token = chainToken
    flowAll = true
    flowAllCount = items.length
    flowAllKind = kind
    flowNotice = ''
    flowBusy = true
    let graphs
    try {
      graphs = await Promise.all(items.map(item => getGraph(item.record)))
    } catch {
      if (token === chainToken) {
        flowAll = false
        flowBusy = false
        switching = false
        flowNotice = 'Some flowmaps could not be loaded'
        drawPoints()
      }
      return
    }
    if (token !== chainToken) return
    switching = false
    flowChain = items.map((item, i) => ({ record: item.record, id: item.id, date: item.date, species: item.species,
      anchor: { lat: item.lat, lon: item.lon }, offset: 0, graph: graphs[i] }))
    chainStations = new Set(items.map(item => item.id))
    flowShown = true
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  // Flowmaps des stations proches du clic (en pixels), les plus proches d'abord
  function flowmapsNear(mx, my, radius = FLOW_CLICK_RADIUS) {
    const maxDistance = radius / scale
    const items = []
    const clickable = new Map()
    if (flowChain.length === 0) {
      if (!hideObs) for (const [id, list] of flowByStation) clickable.set(id, list)
    } else {
      for (const id of chainStations) {
        const list = flowByStation.get(id) ?? flowByStationAll.get(id)
        if (list) clickable.set(id, list)
      }
      for (const id of candidates.keys()) {
        const list = flowByStationAll.get(id) ?? flowByStation.get(id)
        if (list) clickable.set(id, list)
      }
      // Mode « modifier » : tous les points disponibles de la période
      if (editing) for (const [id, list] of flowByStation) if (!clickable.has(id)) clickable.set(id, list)
    }
    const drawnAt = new Map(drawn.map(p => [p.d.id, p]))
    for (const [id, list] of clickable) {
      const [px, py] = projection([list[0].lon, list[0].lat])
      let distance = Math.hypot(transform.x + px * transform.k - mx, transform.y + py * transform.k - my)
      const shown = drawnAt.get(id)
      if (shown) {
        distance = Math.min(distance, Math.hypot(transform.x + shown.x * transform.k - mx, transform.y + shown.y * transform.k - my))
      }
      if (distance > maxDistance) continue
      for (const f of list) items.push({ ...f, distance })
    }
    // Les observations voisines du flowmap affiché en premier (les plus fortes d'abord), puis les plus proches du clic
    const strength = item => matchFor(item)?.weight ?? -1
    items.sort((a, b) =>
      strength(b) - strength(a) ||
      a.distance - b.distance ||
      String(b.date).localeCompare(String(a.date)))
    return items
  }

  async function addFlowmaps(items) {
    const token = chainToken
    const have = new Set(flowChain.map(e => e.record))
    const fresh = items.filter(i => !have.has(i.record))
    if (fresh.length === 0) return
    if (flowChain.length + fresh.length > MAX_ALL_FLOWMAPS) {
      flowNotice = `Too many flowmaps (max ${MAX_ALL_FLOWMAPS})`
      return
    }
    const graphs = await Promise.all(fresh.map(i => getGraph(i.record)))
    if (token !== chainToken) return
    fresh.forEach((item, k) => flowChain.push({ record: item.record, id: item.id, date: item.date, species: item.species,
      anchor: { lat: item.lat, lon: item.lon }, offset: 0, graph: graphs[k] }))
    flowAllCount = flowChain.length
    flowNotice = ''
    chainChanged()
  }

  // Avec un lasso, un clic sur une station sélectionnée la retire de la sélection ; un clic dans le vide ne fait rien
  function removeFromSelection(records) {
    flowChain = flowChain.filter(e => !records.includes(e.record))
    if (flowChain.length === 0) {
      clearFlowmap()
      return
    }
    flowAllCount = flowChain.length
    flowMenu = null
    chainChanged()
  }

  function onFlowClick(mx, my) {
    const items = flowmapsNear(mx, my)
    // Clic juste à côté d'une station : on n'efface rien (sinon un petit écart de la souris vide l'affichage)
    if (items.length === 0 && flowmapsNear(mx, my, FLOW_NEAR_MISS_RADIUS).length > 0) return
    if (highlightMode && flowChain.length > 0) {
      // Mise en valeur : on choisit parmi les flowmaps affichés (un clic dans le vide retire la mise en valeur)
      const shown = items.filter(i => flowChain.some(e => e.record === i.record))
      if (shown.length === 0) setFocus(null)
      else if (shown.length === 1) setFocus(shown[0].record)
      else {
        flowMenu = { ...menuPosition(mx * scale + offX, my * scale + offY, shown.length), items: shown }
        drawPoints()
      }
      return
    }
    if (editing) {
      if (items.length === 0) return
      const inSelection = i => flowChain.some(e => e.record === i.record)
      if (items.every(inSelection)) removeFromSelection(items.map(i => i.record))
      else if (items.length === 1) chooseFlowmap(items[0])
      else {
        flowMenu = { ...menuPosition(mx * scale + offX, my * scale + offY, items.length), items }
        drawPoints()
      }
      return
    }
    if (flowAll && flowAllKind === 'lasso') {
      const selected = items.filter(i => flowChain.some(e => e.record === i.record))
      if (selected.length > 0) {
        removeFromSelection(selected.map(i => i.record))
        return
      }
      if (items.length === 0) return
    }
    if (items.length === 0) {
      clearFlowmap()
    } else if (items.length === 1) {
      chooseFlowmap(items[0])
    } else {
      flowMenu = { ...menuPosition(mx * scale + offX, my * scale + offY, items.length), items }
      drawPoints()
    }
  }

  // Place le menu près du clic, sans jamais dépasser de la carte (on le décale vers la gauche ou le haut)
  const MENU_WIDTH = 240
  const MENU_MAX_HEIGHT = 260
  const MENU_MARGIN = 8

  function menuPosition(x, y, count) {
    const box = svgEl.getBoundingClientRect()
    const menuHeight = Math.min(MENU_MAX_HEIGHT, 36 + count * 58)
    return {
      x: Math.max(MENU_MARGIN, Math.min(x + 12, box.width - MENU_WIDTH - MENU_MARGIN)),
      y: Math.max(MENU_MARGIN, Math.min(y + 12, box.height - menuHeight - MENU_MARGIN))
    }
  }

  // Un voisin du flowmap affiché (ligne « visée » du menu) s'ajoute à la chaîne ; sinon on repart de zéro
  function chooseFlowmap(item) {
    flowMenu = null
    hoveredStation = null
    if (highlightMode && flowChain.some(e => e.record === item.record)) {
      setFocus(item.record)
      return
    }
    if (editing) {
      // Mode « modifier » : un clic bascule le flowmap (retiré s'il est déjà dans la sélection, ajouté sinon)
      if (flowChain.some(e => e.record === item.record)) {
        removeFromSelection([item.record])
      } else {
        const match = showFlowNeighbors ? matchFor(item) : null
        if (match) pushFlowmap(item, match.parentOffset + match.time, chainToken)
        else addFlowmaps([item])
      }
      return
    }
    const match = flowChain.length > 0 ? matchFor(item) : null
    if (match) {
      if (flowChain.some(e => e.record === item.record)) return
      pushFlowmap(item, match.parentOffset + match.time, chainToken)
    } else {
      // Un autre flowmap, sans lien avec l'affichage courant : l'ancien disparaît tout de suite
      const hadDisplay = flowChain.length > 0
      resetChain()
      if (hadDisplay) blankDisplay()
      pushFlowmap(item, 0, chainToken)
    }
  }

  // Liste (lecture seule) des flowmaps affichés, pour le panneau de gauche
  // À appeler quand la liste des flowmaps affichés (flowChain) a changé
  function chainChanged() {
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    syncChainList()
    updateModified()
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function syncChainList() {
    flowList = flowChain.map(e => ({ record: e.record, date: e.date, species: e.species }))
  }

  // Nombre de chargements ou de calculs en cours (graphes, voisins, liste des flowmaps, flux) : > 0 = on affiche l'indicateur
  let pending = $state(0)
  let lastZoomAt = -1e9 // dernier mouvement de zoom ou de déplacement (ms)
  let dataLoads = $state(0) // chargements de données seulement (pas les redessins du zoom) : ce sont eux qui bloquent la carte

  // Mode comparaison : la carte est coupée par une barre ; à gauche les points de la période A, à droite ceux de B
  $effect(() => { loading = pending > 0 })
  $effect(() => {
    if (dataLoads > 0 && !readonly && !compare) {
      // Pas de voile pendant un zoom ou un déplacement (ni juste après) : le redessin qui suit n'est pas un chargement
      let timer
      const arm = delay => { timer = setTimeout(() => { if (performance.now() - lastZoomAt > 500) blocked = true; else arm(100) }, delay) }
      arm(100) // pendant un zoom on réessaie plus tard : si le chargement dure encore, le voile apparaîtra à la fin du geste
      return () => clearTimeout(timer)
    }
    blocked = false
  })

  const MAX_GRAPHS = 600
  const graphCache = new Map()

  // Une même observation a un graphe par version (v1, v2) : la clé du cache porte la version
  function getGraph(record, version = graphVersion) {
    const cacheKey = `${version}|${record}`
    let promise = graphCache.get(cacheKey)
    if (promise) {
      graphCache.delete(cacheKey) // on le remet en dernier : il devient le plus récent
    } else {
      promise = fetch(`${API}/flowmap/${record}?version=${version}`).then(r => {
        if (!r.ok) throw new Error(`flowmap ${record}: ${r.status}`)
        return r.json()
      })
      promise.catch(() => graphCache.delete(cacheKey))
      pending++; dataLoads++
      promise.then(() => { pending--; dataLoads-- }, () => { pending--; dataLoads-- })
    }
    graphCache.set(cacheKey, promise)
    if (graphCache.size > MAX_GRAPHS) graphCache.delete(graphCache.keys().next().value)
    return promise
  }

  let choices = loadChoices()
  sortChoices(choices)

  function syncChoices() {
    choiceList = choices.map((c, i) => ({ name: choiceName(c), count: c.entries.length, kind: c.all ? c.kind : 'chain', period: c.period }))
  }

  function storeChoice(overwrite) {
    if (flowChain.length === 0) return
    // On retient la période de la heatmap utilisée à ce moment-là, pour s'y retrouver quand on compare
    const period = selectionLabels.length > 0 ? selectionLabels.join(' + ') : 'All dates'
    const entries = flowChain.map(e => ({ record: e.record, id: e.id, date: e.date, species: e.species, anchor: e.anchor, offset: e.offset }))
    const snapshot = { entries, all: flowAll, kind: flowAllKind, period }
    if (overwrite && activeChoice >= 0 && choices[activeChoice]) {
      choices[activeChoice] = snapshot
    } else {
      choices.push(snapshot)
    }
    sortChoices(choices)
    activeChoice = choices.indexOf(snapshot)
    syncChoices()
    saveChoices(choices)
    saveChoicesSpecies(species)
    choiceModified = false
  }

  let switching = false

  function blankDisplay() {
    switching = true
    flowRequest++ // un calcul en cours ne doit plus rien dessiner
    crossZone = null
    sideRequest++
    flowChain = [] // la chaîne précédente ne doit pas être redessinée pendant le chargement
    chainStations = new Set()
    lastRenderSig = ''
    arrivalKey = ''
    clearFlows()
    clearCross()
    arrivalG.selectAll('*').remove()
    heatG.selectAll('*').remove()
    drawPoints()
  }

  async function displayChoice(i, keepEditing = false) {
    const c = choices[i]
    if (!c) return
    chainToken++ // annule un chargement en cours
    const token = chainToken
    flowMenu = null
    hoveredStation = null
    flowNotice = ''
    flowBusy = true
    blankDisplay()
    let graphs
    try {
      graphs = await Promise.all(c.entries.map(e => getGraph(e.record)))
    } catch {
      if (token === chainToken) {
        flowBusy = false
        flowNotice = 'Some flowmaps of this choice could not be loaded'
        switching = false
        drawPoints()
      }
      return
    }
    if (token !== chainToken) return
    switching = false
    flowChain = c.entries.map((e, k) => ({ ...e, graph: graphs[k] }))
    flowAll = c.all
    flowAllKind = c.kind
    flowAllCount = flowChain.length
    if (c.all) flowList = []
    else syncChainList()
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    flowShown = true
    activeChoice = i
    editing = keepEditing
    choiceModified = false
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  async function displaySource(src) {
    chainToken++
    const token = chainToken
    flowMenu = null
    hoveredStation = null
    flowNotice = ''
    flowBusy = true
    blankDisplay()
    let graphs
    try {
      graphs = await Promise.all(src.entries.map(e => getGraph(e.record)))
    } catch {
      if (token === chainToken) {
        flowBusy = false
        flowNotice = 'Some flowmaps could not be loaded'
        switching = false
        drawPoints()
      }
      return
    }
    if (token !== chainToken) return
    switching = false
    flowChain = src.entries.map((e, k) => ({ ...e, graph: graphs[k] }))
    flowAll = true
    flowAllKind = 'choice'
    flowAllCount = flowChain.length
    flowList = []
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    flowShown = true
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function deleteChoice(i) {
    const wasActive = activeChoice === i
    choices.splice(i, 1)
    if (wasActive) activeChoice = -1
    else if (activeChoice > i) activeChoice--
    syncChoices()
    saveChoices(choices)
    if (!wasActive) return
    if (choices.length > 0) displayChoice(Math.min(i, choices.length - 1))
    else clearFlowmap()
  }

  // La sélection affichée diffère-t-elle du choix actif ? (sert à n'afficher « Update » qu'après une modification)
  const signature = list => list.map(e => e.record).sort().join(',')
  function updateModified() {
    const c = choices[activeChoice]
    choiceModified = !!c && signature(flowChain) !== signature(c.entries)
  }

  function resetChain() {
    chainToken++
    flowRequest++
    sideRequest++
    lastRenderSig = ''
    crossZone = null
    focusRecord = null
    focusInfo = null
    switching = false
    activeChoice = -1
    editing = false
    choiceModified = false
    flowChain = []
    flowAll = false
    flowBusy = false
    flowNotice = ''
    syncChainList()
    chainStations = new Set()
    flowRecord = null
    flowShown = false
    flowMaxTime = 0
  }

  async function pushFlowmap(item, offset, token) {
    let graph
    try {
      graph = await getGraph(item.record)
    } catch {
      if (token === chainToken) {
        switching = false
        flowNotice = 'This flowmap could not be loaded'
        drawPoints()
      }
      return
    }
    if (token !== chainToken) return
    switching = false
    flowChain.push({ record: item.record, id: item.id, date: item.date, species: item.species, anchor: { lat: item.lat, lon: item.lon }, offset, graph })
    syncChainList()
    chainStations.add(item.id)
    if (flowAll) flowAllCount = flowChain.length
    flowRecord = item.record
    flowShown = true
    updateModified()
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function matchFor(item) {
    const found = candidates.get(item.id)
    if (!found || !item.date) return null
    const matches = found.matches.filter(m => m.dates.includes(item.date))
    if (matches.length === 0) return null
    return matches.reduce((best, m) => (m.weight > best.weight ? m : best))
  }

  // Échap : ferme d'abord le menu, puis sort du flowmap affiché
  function onEscape(e) {
    if (e.key !== 'Escape' || readonly) return
    if (lassoMode) { lassoMode = false; return } // Échap annule le lasso armé
    if (crossPick) { crossPick = false; return } // ... et le choix d'une zone de croisements
    if (flowMenu) closeFlowMenu()
    else if (flowChain.length > 0) clearFlowmap()
  }

  function closeFlowMenu() {
    flowMenu = null
    hoveredStation = null
    drawPoints()
  }

  function hoverFlowItem(item) {
    hoveredStation = item === null ? null : item.id
    drawPoints()
  }

  function removeFlowmap(record) {
    const i = flowChain.findIndex(e => e.record === record)
    if (i < 0) return
    if (flowChain.length <= 1) {
      clearFlowmap()
      return
    }
    flowChain.splice(i, 1)
    const base = Math.min(...flowChain.map(e => e.offset))
    if (base > 0) {
      for (const e of flowChain) e.offset -= base
    }
    flowMenu = null
    chainChanged()
  }

  function removeLastFlowmap() {
    if (flowChain.length <= 1) {
      clearFlowmap()
      return
    }
    flowChain.pop()
    flowMenu = null
    chainChanged()
  }

  function clearFlowmap() {
    flowMenu = null
    hoveredStation = null
    resetChain()
    if (flowCtx) drawFlowmap()
    loadCandidates()
    if (ctx) drawPoints()
  }

  const FLOW_WIDTH = 12
  const FLOW_BATCH = 6
  // Flux déjà calculés (identifiant de flowmap -> flux), valables pour une seule vue
  const MAX_CACHED_FLOWMAPS = 1500
  const flowCache = new Map()
  let flowCacheView = ''
  // Empreinte du dernier dessin complet des flux (échelle, taille, flowmaps) : un simple déplacement ne les redessine pas
  let lastRenderSig = ''
  let chainKeyNow = ''
  const chainKey = () => `${graphVersion}|${flowChain.map(e => e.record).join(',')}`
  function cachedFlows(key, current) {
    const hit = flowCache.get(key)
    if (!hit) return null
    flowCache.delete(key) // le plus récemment utilisé passe en dernier
    const dx = current.x - hit.x
    const dy = current.y - hit.y
    if (dx === 0 && dy === 0) return hit.flows
    return hit.flows.map(f => ({ ...f, points: f.points.map(p => ({ ...p, point: [p.point[0] + dx, p.point[1] + dy] })) }))
  }
  let flowTransform = d3.zoomIdentity
  let flowRequest = 0

  let arrivalKey = ''
  let arrivalTransform = d3.zoomIdentity
  let arrivalOrigin = { x0: 0, y0: 0 }

  // Couches de densité (arrivées et croisements) : même grille, même transformation
  function drawArrivals() {
    if (!arrivalLayer) return
    const current = transform
    const key = (showArrivals || showCrossHeat) && flowChain.length
      ? `${showArrivals}${showCrossHeat}|${flowChain.map(e => e.record).join(',')}|${current.k}|${current.x}|${current.y}`
      : ''
    if (key === arrivalKey) return
    arrivalKey = key
    arrivalTransform = current
    // La grille de densité couvre toute la zone visible du canvas (pas seulement le cadre mesuré au chargement)
    const vb = visibleBox()
    arrivalOrigin = { x0: vb.x0, y0: vb.y0 }
    arrivalLayer.attr('transform', `translate(${vb.x0}, ${vb.y0})`)
    heatLayer.attr('transform', `translate(${vb.x0}, ${vb.y0})`)
    arrivalG.selectAll('*').remove()
    heatG.selectAll('*').remove()
    if (key === '') return
    if (showCrossHeat) drawCrossHeat(heatG, findCrossings(flowChain, graphVersion).points, projection, current, vb)
    if (showArrivals) drawArrivalShapes(arrivalG, flowChain, projection, current, vb)
  }


  let crossMax = $state(0)

  // Racine : la plupart des croisements sont faibles, on garde de la différence entre 2, 3 et 4 flowmaps
  const overlapColor = (n, max = crossMax) => crossingColor(max > crossMin ? Math.sqrt((n - crossMin) / (max - crossMin)) : 1)



  // Couleur d'un flux : en superposition, la teinte de son côté (échelle de temps ou couleur unie) ; sinon temps / couleur unique
  function flowStroke(f, maxTime) {
    if (sideTint) return overlayColors === 'duo' ? duoColor(sideTint) : sideTimeColor(sideTint, f.t / maxTime)
    return monoFlows ? FLOW_MONO : flowTimeColor(f.t / maxTime)
  }

  // Couleur d'arrivée d'un flux fusionné (dégradé le long du flux) ; null = couleur unie
  function flowEnd(f, maxTime) {
    if (f.t2 === undefined || sideTint || monoFlows) return null
    return flowTimeColor(f.t2 / maxTime)
  }

  function recolorLayer(chain, maxTime) {
    clearCross()
    const opacity = () => (sideTint ? 0.7 : 0.8)
    if (!showCrossings) {
      // Aspect normal (une mise en valeur précédente avait estompé certains flux) : couleur du temps ou couleur unique
      flowStyle = { stroke: f => flowStroke(f, maxTime), end: f => flowEnd(f, maxTime), opacity, order: null }
      paintFlows()
      return 0
    }
    flowStyle = { stroke: () => FLOW_NEUTRAL, opacity, order: null }
    paintFlows()
    const { profiles } = findCrossings(chain, graphVersion)
    const pieces = []
    for (const f of flowData) {
      const hits = profiles.get(edgeKey(f.e, f.points[0].parentId, f.points[0].childId))
      if (!hits) continue
      for (const [n, runs] of overlapRuns(hits, flowLengthPx(f), crossMin)) pieces.push({ f, n, runs })
    }
    const max = d3.max(pieces, p => p.n) || 0
    // niveaux croissants (les plus forts par-dessus), puis par épaisseur : chaque groupe est tracé en un seul trait
    pieces.sort((a, b) => a.n - b.n || widthKey(a.f.weight) - widthKey(b.f.weight))
    crossPieces = pieces.map(p => ({ ...p, color: overlapColor(p.n, max), opacity: 0.95 }))
    paintCross()
    return max
  }

  let focusRecord = $state(null)
  let focusInfo = $state(null) // { date, species, crossings } pour la légende

  function setFocus(record) {
    focusRecord = record
    recolorFlows()
    drawPoints()
  }

  function applyFocus() {
    const index = flowChain.findIndex(e => e.record === focusRecord)
    if (index < 0) {
      focusRecord = null
      focusInfo = null
      crossMax = recolorLayer(flowChain, lastFlowMax)
      return
    }
    const mine = f => f.e === index
    flowStyle = {
      stroke: f => flowStroke(f, lastFlowMax),
      opacity: f => (mine(f) ? 0.95 : 0.1),
      order: (a, b) => (mine(a) ? 1 : 0) - (mine(b) ? 1 : 0) || a.t - b.t,
    }
    paintFlows()

    // Croisements du flowmap choisi avec tous les autres
    const { profiles } = findCrossings(flowChain, graphVersion)
    const pieces = []
    for (const f of flowData) {
      if (!mine(f)) continue
      const hits = profiles.get(edgeKey(f.e, f.points[0].parentId, f.points[0].childId))
      if (!hits) continue
      for (const [n, runs] of overlapRuns(hits, flowLengthPx(f), crossMin, 8)) pieces.push({ f, n, runs })
    }
    const max = d3.max(pieces, p => p.n) || 0
    // niveaux croissants (les plus forts par-dessus), puis par épaisseur : chaque groupe est tracé en un seul trait
    pieces.sort((a, b) => a.n - b.n || widthKey(a.f.weight) - widthKey(b.f.weight))
    crossPieces = pieces.map(p => ({ ...p, color: overlapColor(p.n, Math.max(max, 3)), opacity: 1 }))
    paintCross()
    crossMax = max
    const e = flowChain[index]
    focusInfo = { date: e.date, species: e.species, crossings: pieces.length }
  }

  function recolorFlows() {
    if (!flowCtx) return
    if (highlightMode && focusRecord) { applyFocus(); return }
    focusInfo = null
    crossMax = recolorLayer(flowChain, lastFlowMax)
  }


  function resetFlowCacheIfViewChanged(viewKey) {
    if (viewKey !== flowCacheView) {
      flowCache.clear()
      flowCacheView = viewKey
    }
  }

  // Calcule les flèches d'un flowmap en pixels écran pour la vue `current` (le résultat est gardé en cache)
  async function computeEntryFlows(entry, current, viewKey) {
    const layout = await import('../../../flowmap/flowpat-layout/index.js')
    const cacheKey = `${graphVersion}|${entry.record}`

    let flows = cachedFlows(cacheKey, current)
    if (!flows) {
      const nodes = layout.toNodeDict(entry.graph)
      alignStart(nodes, entry.anchor)
      for (const node of Object.values(nodes)) {
        const [x, y] = current.apply(projection([node.lon, node.lat]))
        node.lon = x
        node.lat = y
      }
      flows = await layout.computeFlowMap(nodes, FLOW_WIDTH)
      layout.adjustControlPointDistance(flows, 1)
      // Si la vue a changé pendant le calcul, ce résultat ne correspond plus à elle : on ne le garde pas
      if (flowCacheView !== viewKey) return flows
    }

    flowCache.set(cacheKey, { flows, x: current.x, y: current.y })
    if (flowCache.size > MAX_CACHED_FLOWMAPS) {
      flowCache.delete(flowCache.keys().next().value)
    }
    return flows
  }

  // Copie des flèches avec leur temps (t), leur temps d'arrivée (t2) et le numéro de leur flowmap (e)
  function withTimes(entry, flows, index) {
    return flows.map(f => ({ ...f, t: entry.offset + f.time, t2: endTime(entry, f), e: index }))
  }

  // `quiet` : simple redessin après un zoom ou un déplacement, qui ne bloque pas la carte
  async function drawFlowmap(quiet = false) {
    pending++; if (!quiet) dataLoads++
    try {
      await drawFlowmapNow(quiet)
    } catch (e) {
      console.error(e)
      flowBusy = false
      flowNotice = 'The flowmaps could not be computed'
    } finally { pending--; if (!quiet) dataLoads-- }
  }

  async function drawFlowmapNow(quiet = false) {
    const myRequest = ++flowRequest
    chainKeyNow = chainKey()
    if (crossZone && crossZone.chainKey !== chainKeyNow) crossZone = null
    drawArrivals()
    const merged = mergeFlows && !showCrossHeat && flowChain.length > 1
    const sig = flowChain.length === 0 ? '' : `${transform.k}|${width}|${height}|${graphVersion}|${merged ? `M${flowRadius}/${flowWindow}` : ''}|${flowChain.map(e => `${e.record}:${e.offset}`).join(',')}`
    if (sig !== '' && sig === lastRenderSig && flowData.length > 0) {
      flowBusy = false
      return
    }
    lastRenderSig = ''
    if (flowChain.length === 0) {
      clearFlows()
      clearCross()
      crossMax = 0
      return
    }
    // Chaque flowmap est calculé à part (ses nœuds en pixels écran), puis tous sont dessinés ensemble
    const current = transform
    let chain = [...flowChain]
    let mergeFailed = false
    if (merged) {
      // Un seul graphe calculé par le pipeline pour toute la sélection (le serveur le garde : la 2e fois est immédiate)
      flowBusy = true
      flowNotice = 'Computing the merged flowmap…'
      if (!quiet) {
        // Le calcul ne part que quand on a fini de cliquer : un nouveau clic dans l'attente annule celle-ci
        await new Promise(r => setTimeout(r, MERGE_DELAY)) // l'attente compte comme un chargement : même voile que le calcul
        if (myRequest !== flowRequest) return
      }
      try {
        const entry = await fetchMerged(chain, myRequest)
        if (!entry) return
        chain = [entry]
        flowNotice = ''
      } catch (e) {
        if (myRequest !== flowRequest) return
        mergeFailed = true
        flowNotice = `Merge failed: ${e.message}`
        flowBusy = false
      }
    }
    // Le temps max est celui des nœuds : les derniers nœuds n'ont pas de flux sortant
    const maxTime = d3.max(chain, e => e.offset + (d3.max(e.graph.nodes, n => n.time) || 0)) || 1
    flowMaxTime = Math.round(maxTime)
    const viewKey = `${current.k}|${width}|${height}`
    resetFlowCacheIfViewChanged(viewKey)
    flowBusy = chain.length > 10
    flowProgress = 0
    if (flowAll) flowAllCount = flowChain.length
    const all = []
    for (let i = 0; i < chain.length; i += FLOW_BATCH) {
      if (myRequest !== flowRequest) return
      const batch = chain.slice(i, i + FLOW_BATCH)
      const results = await Promise.all(batch.map(async (entry, k) => {
        const flows = await computeEntryFlows(entry, current, viewKey)
        return withTimes(entry, flows, i + k)
      }))
      all.push(...results.flat())
      flowProgress = Math.min(i + FLOW_BATCH, chain.length, flowAllCount)
    }
    if (myRequest !== flowRequest) return
    flowBusy = false
    flowTransform = current
    const drawn = await renderFlows(all, maxTime)
    if (!drawn || myRequest !== flowRequest) return
    if (!mergeFailed) lastRenderSig = sig
  }

  let sideChains = { A: [], B: [] }
  let sideRequest = 0
  let sideFlowTransform = d3.zoomIdentity
  let sideLayerA, sideLayerB, sideClipA, sideClipB
  // Superposition : les deux choix couvrent toute la carte (pas de coupure) et leurs couleurs se mélangent
  function updateSideClips() {
    if (!sideClipA) return
    const BIG = 1e5
    sideClipA.attr('x', -BIG).attr('y', -BIG).attr('width', 2 * BIG).attr('height', 2 * BIG)
    sideClipB.attr('x', -BIG).attr('y', -BIG).attr('width', 2 * BIG).attr('height', 2 * BIG)
    const blend = !dark ? 'multiply' : null
    for (const layer of [sideLayerA, sideLayerB]) d3.select(layer.node().parentNode).style('mix-blend-mode', blend)
  }

  // Superposition : chaque couche affiche l'un des choix enregistrés (A en bleu, B en vert)
  const sideToken = { A: 0, B: 0 }

  async function chooseSide(side, index) {
    const token = ++sideToken[side]
    const c = index >= 0 ? choices[index] : null
    if (!c) {
      sideChains[side] = []
      await drawSides()
      drawPoints()
      return
    }
    pending++
    try {
      const graphs = await Promise.all(c.entries.map(e => getGraph(e.record)))
      if (token !== sideToken[side]) return
      sideChains[side] = c.entries.map((e, k) => ({ ...e, graph: graphs[k] }))
    } catch {
      if (token === sideToken[side]) sideChains[side] = []
    } finally {
      pending--
    }
    if (token !== sideToken[side]) return
    await drawSides()
    drawPoints()
    loadCandidates()
  }

  async function drawSides() {
    pending++
    try { await drawSidesNow() } finally { pending-- }
  }

  async function drawSidesNow() {
    const myRequest = ++sideRequest
    const clearAll = () => {
      sideLayerA.selectAll('path').remove(); sideLayerB.selectAll('path').remove()
    }
    if (!compare || (sideChains.A.length === 0 && sideChains.B.length === 0)) {
      clearAll()
      return
    }
    const current = transform
    const viewKey = `${current.k}|${width}|${height}`
    resetFlowCacheIfViewChanged(viewKey)
    const entryFlows = async (entry, index) => {
      const flows = await computeEntryFlows(entry, current, viewKey)
      return withTimes(entry, flows, index)
    }
    const vb = visibleBox()
    const marginX = vb.x1 - vb.x0
    const marginY = vb.y1 - vb.y0
    const plan = {}
    for (const side of ['A', 'B']) {
      const layer = side === 'A' ? sideLayerA : sideLayerB
      const entries = sideChains[side]
      if (entries.length === 0) {
        layer.selectAll('path').remove()
        continue
      }
      const needed = entries.map((entry, i) => ({ entry, i })).filter(({ entry }) => {
        let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
        for (const n of entry.graph.nodes) {
          const [x, y] = current.apply(projection([n.lon, n.lat]))
          if (x < x0) x0 = x
          if (x > x1) x1 = x
          if (y < y0) y0 = y
          if (y > y1) y1 = y
        }
        if (x1 < vb.x0 - marginX || x0 > vb.x1 + marginX || y1 < vb.y0 - marginY || y0 > vb.y1 + marginY) return false
        return true
      })
      plan[side] = { layer, entries, needed, all: [] }
    }

    const jobs = []
    const longest = Math.max(plan.A?.needed.length ?? 0, plan.B?.needed.length ?? 0)
    for (let i = 0; i < longest; i++) {
      for (const side of ['A', 'B']) if (plan[side]?.needed[i]) jobs.push({ side, ...plan[side].needed[i] })
    }
    for (let i = 0; i < jobs.length; i += FLOW_BATCH) {
      if (myRequest !== sideRequest) return
      const batch = jobs.slice(i, i + FLOW_BATCH)
      const results = await Promise.all(batch.map(j => entryFlows(j.entry, j.i)))
      batch.forEach((j, k) => plan[j.side].all.push(...results[k]))
    }
    if (myRequest !== sideRequest) return

    for (const side of ['A', 'B']) {
      if (!plan[side]) continue
      const { layer, entries, all } = plan[side]
      const maxTime = d3.max(entries, e => e.offset + (d3.max(e.graph.nodes, n => n.time) || 0)) || 1
      sideFlowTransform = current
      const flows = all.sort((a, b) => a.t - b.t)
      const line = d3.line().curve(d3.curveBasis)
      layer.attr('transform', null)
      layer.selectAll('path')
        .data(flows)
        .join('path')
        .attr('d', f => line(f.points.map(q => q.point)))
        .attr('fill', 'none')
        .attr('stroke', f => overlayColors === 'duo' ? duoColor(side) : sideTimeColor(side, f.t / maxTime))
        .attr('stroke-width', f => f.weight)
        .attr('stroke-opacity', 0.7)
    }
  }

  let flowData = []
  let flowStyle = null // { stroke(f), opacity(f), order } ; null = aspect normal
  let flowCanvasEl = $state()
  let flowCtx = null
  let flowPaintToken = 0
  let flowPaintedAt = d3.zoomIdentity
  // Tronçons de croisement (pointillés colorés par-dessus les flux), eux aussi sur canvas : { f, n, dash, color, opacity }
  let crossPieces = []
  let crossCanvasEl = $state()
  let crossCtx = null
  let crossPaintToken = 0
  let crossPaintedAt = d3.zoomIdentity
  const nextTurn = () => new Promise(resolve => setTimeout(resolve, 0))
  const defaultFlowStyle = () => ({ stroke: f => flowStroke(f, lastFlowMax), end: f => flowEnd(f, lastFlowMax), opacity: () => (sideTint ? 0.7 : 0.8), order: null })

  // Les flux sont aux coordonnées de flowTransform : u' = kk·u + (x, y) pour passer à la vue courante
  function applyFlowView(c) {
    const kk = transform.k / flowTransform.k
    const x = transform.x - flowTransform.x * kk
    const y = transform.y - flowTransform.y * kk
    c.setTransform(ratio * scale * kk, 0, 0, ratio * scale * kk, ratio * (offX + scale * x), ratio * (offY + scale * y))
  }


  function clearCross() {
    crossPieces = []
    crossPaintToken++
    if (crossCtx && crossCanvasEl) {
      crossCtx.setTransform(1, 0, 0, 1, 0, 0)
      crossCtx.clearRect(0, 0, crossCanvasEl.width, crossCanvasEl.height)
    }
  }

  async function paintCross(sliced = true) {
    if (!crossCanvasEl || !crossCtx) return true
    pending++
    try { return await paintCrossNow(sliced) } finally { pending-- }
  }

  async function paintCrossNow(sliced) {
    const token = ++crossPaintToken
    crossPaintedAt = transform
    crossCanvasEl.style.transform = ''
    const c = crossCtx
    c.setTransform(1, 0, 0, 1, 0, 0)
    c.clearRect(0, 0, crossCanvasEl.width, crossCanvasEl.height)
    if (crossPieces.length === 0) return true
    applyFlowView(c)
    const BATCH = 3000
    let sliceStart = performance.now()
    let i = 0
    while (i < crossPieces.length) {
      const first = crossPieces[i]
      c.beginPath()
      let count = 0
      const key = widthKey(first.f.weight)
      while (i < crossPieces.length && count < BATCH && crossPieces[i].color === first.color && crossPieces[i].opacity === first.opacity &&
             widthKey(crossPieces[i].f.weight) === key) {
        const p = crossPieces[i]
        const S = curveSamples(p.f)
        // Le motif pointillé d'origine (voir dashFor) colorie tout le flux SAUF les zones de croisement : on garde ce rendu
        let from = 0
        for (const [a, b] of p.runs) {
          if (a > from) addRun(c, S, from, a)
          from = b
        }
        if (from < 1) addRun(c, S, from, 1)
        i++; count++
      }
      c.strokeStyle = first.color
      c.lineWidth = widthOf(key)
      c.lineJoin = 'round'
      c.globalAlpha = first.opacity
      c.stroke()
      if (sliced && performance.now() - sliceStart > 12) {
        await nextTurn()
        if (token !== crossPaintToken) return false
        sliceStart = performance.now()
      }
    }
    c.globalAlpha = 1
    return token === crossPaintToken
  }

  function clearFlows() {
    flowData = []
    flowPaintToken++
    if (flowCtx && flowCanvasEl) {
      flowCtx.setTransform(1, 0, 0, 1, 0, 0)
      flowCtx.clearRect(0, 0, flowCanvasEl.width, flowCanvasEl.height)
    }
  }

  async function paintFlows(sliced = true) {
    if (!flowCanvasEl || !flowCtx) return true
    pending++ // l'indicateur « Loading » (et le blocage de l'export) couvrent aussi le dessin
    try { return await paintFlowsNow(sliced) } finally { pending-- }
  }

  async function paintFlowsNow(sliced) {
    const token = ++flowPaintToken
    flowPaintedAt = transform
    flowCanvasEl.style.transform = ''
    const c = flowCtx
    c.setTransform(1, 0, 0, 1, 0, 0)
    c.clearRect(0, 0, flowCanvasEl.width, flowCanvasEl.height)
    if (flowData.length === 0) return true
    applyFlowView(c)
    const style = flowStyle ?? defaultFlowStyle()
    const list = style.order ? [...flowData].sort(style.order) : flowData
    const line = d3.line().curve(d3.curveBasis).context(c)
    let sliceStart = performance.now()
    for (let i = 0; i < list.length; i++) {
      const f = list[i]
      c.beginPath()
      line(f.points.map(p => p.point))
      const last = style.end ? style.end(f) : null
      if (last) {
        // Un seul dégradé de couleur le long du flux, de la couleur du temps de départ à celle du temps d'arrivée
        const a = f.points[0].point
        const z = f.points[f.points.length - 1].point
        const g = c.createLinearGradient(a[0], a[1], z[0], z[1])
        g.addColorStop(0, style.stroke(f))
        g.addColorStop(1, last)
        c.strokeStyle = g
      } else c.strokeStyle = style.stroke(f)
      c.lineWidth = f.weight > 0 ? f.weight : 1e-6 // un canvas ignore une épaisseur nulle (il garderait la précédente)
      c.globalAlpha = style.opacity(f)
      c.stroke()
      if (sliced && performance.now() - sliceStart > 12) {
        await nextTurn()
        if (token !== flowPaintToken) return false
        sliceStart = performance.now()
      }
    }
    c.globalAlpha = 1
    return token === flowPaintToken
  }

  // Les flux calculés remplacent les précédents
  async function renderFlows(flows, maxTime, final = true) {
    lastFlowMax = maxTime
    flows.sort((a, b) => a.t - b.t)
    flowData = flows
    flowStyle = null
    clearCross() // les tronçons de croisement sont recalculés (recolorFlows) pour les nouveaux flux
    const done = await paintFlows(true)
    if (!done) return false
    if (final && (showCrossings || (highlightMode && focusRecord))) recolorFlows()
    return true
  }

  // Export : les flux en éléments SVG, aux coordonnées de la vue courante (même aspect qu'à l'écran)
  function flowsToSvg() {
    if (flowData.length === 0) return ''
    const style = flowStyle ?? defaultFlowStyle()
    const list = style.order ? [...flowData].sort(style.order) : flowData
    const line = d3.line().curve(d3.curveBasis)
    const kk = transform.k / flowTransform.k
    const x = transform.x - flowTransform.x * kk
    const y = transform.y - flowTransform.y * kk
    const paths = list.map(f => `<path d="${line(f.points.map(p => p.point))}" fill="none" stroke="${style.stroke(f)}" stroke-width="${f.weight}" stroke-opacity="${style.opacity(f)}"/>`)
    return `<g transform="translate(${x}, ${y}) scale(${kk})">${paths.join('')}</g>`
  }

  function crossToSvg() {
    if (crossPieces.length === 0) return ''
    const line = d3.line().curve(d3.curveBasis)
    const kk = transform.k / flowTransform.k
    const x = transform.x - flowTransform.x * kk
    const y = transform.y - flowTransform.y * kk
    const paths = crossPieces.map(p => `<path d="${line(p.f.points.map(q => q.point))}" pathLength="1000" fill="none" stroke="${p.color}" stroke-width="${p.f.weight}" stroke-dasharray="${dashText(dashFor(p.runs))}" stroke-opacity="${p.opacity}"/>`)
    return `<g transform="translate(${x}, ${y}) scale(${kk})">${paths.join('')}</g>`
  }

  const endTime = (entry, f) => entry.times ? entry.offset + (entry.times.get(String(f.points[0].childId)) ?? f.time) : undefined
  const MERGE_DELAY = 400 // ms sans nouveau clic avant de lancer le calcul d'un flowmap regroupé
  const mergedMemo = new Map() // clé du serveur -> graphe brut
  async function fetchMerged(chain, request) {
    const records = chain.map(e => e.record)
    const post = await fetch(`${API}/flowmap-merge`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ records, version: graphVersion, radius: flowRadius, window: flowWindow })
    })
    if (!post.ok) throw new Error((await post.json().catch(() => ({}))).detail || `server error ${post.status}`)
    const { key } = await post.json()
    let raw = mergedMemo.get(key)
    if (!raw) {
      for (;;) {
        const status = await (await fetch(`${API}/flowmap-merge/${key}`)).json()
        if (request !== flowRequest) return null
        if (status.status === 'done') break
        if (status.status === 'error') throw new Error(status.message || 'computation failed')
        await new Promise(r => setTimeout(r, 1000))
      }
      raw = await (await fetch(`${API}/flowmap-merge/${key}/graph`)).json()
      mergedMemo.set(key, raw)
      if (mergedMemo.size > 3) mergedMemo.delete(mergedMemo.keys().next().value)
    }
    return scaleMerged(raw, key, chain)
  }


  // Pendant un zoom, on déplace les flux déjà calculés (ils seront recalculés à la fin)
  function moveFlowmap() {
    if (sideLayerA) {
      const ks = transform.k / sideFlowTransform.k
      const move = `translate(${transform.x - sideFlowTransform.x * ks}, ${transform.y - sideFlowTransform.y * ks}) scale(${ks})`
      sideLayerA.attr('transform', move)
      sideLayerB.attr('transform', move)
    }
    const ka = transform.k / arrivalTransform.k
    const densityMove = `translate(${transform.x - arrivalTransform.x * ka}, ${transform.y - arrivalTransform.y * ka}) scale(${ka}) translate(${arrivalOrigin.x0}, ${arrivalOrigin.y0})`
    arrivalLayer.attr('transform', densityMove)
    heatLayer.attr('transform', densityMove)
  }

  let svgEl = $state()
  let analysisSvgEl = $state()
  let canvasEl = $state()
  let tip = $state(null)
  let quadtree = null
  let hovered = null
  let detailCache = new Map()

  function findNearestPoint(mx, my) {
    const [x, y] = transform.invert([mx, my])
    const found = quadtree.find(x, y, 6 / transform.k)
    return found ? found.d : null
  }

  // Lasso (Maj + glisser) : affiche d'un coup les flowmaps des stations entourées
  let lassoLayer
  let lassoPoints = null
  let lassoJustDone = false

  function lassoStart(event) {
    if (!(event.shiftKey || lassoMode) || !showFlowmaps || neighborMode || compare || readonly || blocked || event.button !== 0) return
    event.stopImmediatePropagation()
    lassoPoints = [d3.pointer(event, svgEl)]
    flowMenu = null
    hoveredStation = null
    drawPoints() // le menu fermé ne doit plus laisser ses stations repérées
    window.addEventListener('mousemove', lassoMove)
    window.addEventListener('mouseup', lassoEnd)
  }

  function lassoMove(event) {
    lassoPoints.push(d3.pointer(event, svgEl))
    lassoLayer.attr('d', 'M' + lassoPoints.map(p => p.join(',')).join('L') + 'Z')
  }

  function lassoEnd() {
    window.removeEventListener('mousemove', lassoMove)
    window.removeEventListener('mouseup', lassoEnd)
    const polygon = lassoPoints
    lassoPoints = null
    lassoLayer.attr('d', null)
    lassoJustDone = true
    setTimeout(() => { lassoJustDone = false })
    lassoMode = false // le bouton « Lasso » sert pour UNE sélection : l'outil se désarme
    if (polygon.length < 3) return
    const items = []
    for (const list of flowByStation.values()) {
      const [px, py] = projection([list[0].lon, list[0].lat])
      if (d3.polygonContains(polygon, [transform.x + px * transform.k, transform.y + py * transform.k])) items.push(...list)
    }
    if (editing) {
      const have = new Set(flowChain.map(e => e.record))
      const fresh = items.filter(i => !have.has(i.record))
      if (fresh.length === 0) flowNotice = 'Nothing new inside the lasso'
      else addFlowmaps(fresh)
    } else if (items.length === 0) flowNotice = 'No flowmap inside the lasso'
    else if (items.length > MAX_ALL_FLOWMAPS) flowNotice = `${items.length} flowmaps in the lasso: too many (max ${MAX_ALL_FLOWMAPS}), draw a smaller one`
    else showAllFlowmaps(items, 'lasso')
  }

  // ---- Zone de croisements : point ou zone où les flowmaps se croisent le plus (coordonnées + dates) ----
  const CROSS_ZONE_PX = 24 // rayon de la zone, en pixels écran au moment de la sélection

  const toScreen = p => {
    const [px, py] = projection([p.lon, p.lat])
    return [transform.x + px * transform.k, transform.y + py * transform.k]
  }



  function selectCrossZone(sx, sy, snap) {
    const chain = flowChain
    const points = findCrossings(chain, graphVersion).points
    const peak = findPeak(points, transform, projection, snap ? { x: sx, y: sy, r: CROSS_ZONE_PX * 1.5 } : null)
    if (!peak) {
      crossZone = null
      flowNotice = snap ? 'No crossing near this point' : 'No crossing to select'
      return
    }
    flowNotice = ''
    // Rayon de la zone en km (la zone est géographique : elle reste la même quand on zoome)
    const [lon0, lat0] = projection.invert(transform.invert([peak.x, peak.y]))
    const [lon1, lat1] = projection.invert(transform.invert([peak.x + CROSS_ZONE_PX, peak.y]))
    const radiusKm = kmBetween(lon0, lat0, lon1, lat1)
    crossZone = { ...buildCrossZone(points, chain, lon0, lat0, radiusKm), chainKey: chainKey() }
    // Zone hors de l'écran : on y amène la carte
    const [zx, zy] = toScreen(crossZone)
    if (zx < 0 || zy < 0 || zx > width || zy > height) {
      const [px, py] = projection([crossZone.lon, crossZone.lat])
      svg.transition().duration(500).call(zoom.translateTo, px, py)
    }
    drawPoints()
  }

  export function findCrossMax() { selectCrossZone(0, 0, false) }

  function onClick(event) {
    if (lassoJustDone || readonly || blocked) return
    const [mx, my] = d3.pointer(event, svgEl)
    if (crossPick) {
      crossPick = false
      selectCrossZone(mx, my, true)
      return
    }
    if (neighborMode) {
      if (quadtree === null) return
      const d = findNearestPoint(mx, my)
      if (d !== null) focus = d
    } else if (showFlowmaps) {
      onFlowClick(mx, my)
    }
  }

  function drawRadius(center) {
    if (center === null) {
      neighborLayer.attr('d', null)
      return
    }
    const circle = d3.geoCircle().center([center.lon, center.lat]).radius(radius / 111.2)
    neighborLayer.attr('d', path(circle()))
  }

  function onMouseMove(event) {
    if (!showTips || quadtree === null || compare) return
    const [mx, my] = d3.pointer(event, svgEl)
    const d = findNearestPoint(mx, my)
    if (d === null) {
      hovered = null
      tip = null
      return
    }
    if (d !== hovered) {
      hovered = d
      loadStationDetail(d)
    }
    const detail = detailCache.get(`${d.id}|${ranges}`)
    tip = { x: mx * scale + offX, y: my * scale + offY, count: d.count, name: detail ? detail.station_id : '', lines: detail ? detail.lines : [] }
  }

  async function loadStationDetail(d) {
    const key = `${d.id}|${ranges}`
    if (detailCache.has(key)) return
    const response = await fetch(`${API}/station/${d.id}?ranges=${ranges}&species=${species}`)
    const detail = await response.json()
    const counts = colorBy === 'month' ? detail.by_month : detail.by_year
    detail.lines = Object.entries(counts).map(([k, n]) => `${colorBy === 'month' ? MONTHS[k - 1] : k} : ${n}`)
    detailCache.set(key, detail)
    if (hovered === d && tip) tip = { ...tip, name: detail.station_id, lines: detail.lines }
  }

  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

  function valueName(v) {
    return colorBy === 'month' ? MONTHS[v - 1] : v
  }

  let width = 0
  let height = 0
  let projection
  let path
  let hexLayer
  let arrivalLayer
  let arrivalG
  let heatG
  let heatLayer // heatmap des croisements : au-dessus des flux (calque à part)
  let lastFlowMax = 1
  let neighborLayer
  let ctx
  let ratio = 1
  let drawn = []
  let transform = d3.zoomIdentity
  let zoomK = 1

  let svg
  let zoom

  let bgEl = $state()
  let bgCtx
  let landBase2D = null
  let landDetail2D = null
  let borders2D = null
  let bgDrawing = false

  let scale = 1
  let offX = 0
  let offY = 0

  function visibleBox() {
    if (!canvasEl) return { x0: 0, y0: 0, x1: width, y1: height } // carte démontée
    const x0 = -offX / scale
    const y0 = -offY / scale
    return { x0, y0, x1: x0 + canvasEl.width / ratio / scale, y1: y0 + canvasEl.height / ratio / scale }
  }

  function resize() {
    if (!svgEl || !canvasEl || !bgEl) return
    const rect = svgEl.getBoundingClientRect()
    if (rect.width === 0 || rect.height === 0) return
    scale = Math.min(rect.width / width, rect.height / height)
    offX = (rect.width - width * scale) / 2
    offY = (rect.height - height * scale) / 2
    updateSideClips()
    ratio = window.devicePixelRatio || 1
    // Changer la taille d'un canvas l'efface : on ne le touche que si elle change vraiment
    const w = Math.round(rect.width * ratio)
    const h = Math.round(rect.height * ratio)
    const flowsLost = !!flowCanvasEl && (flowCanvasEl.width !== w || flowCanvasEl.height !== h)
    for (const c of [flowCanvasEl, crossCanvasEl, canvasEl, bgEl]) {
      if (c && (c.width !== w || c.height !== h)) { c.width = w; c.height = h }
    }
    drawBackground()
    drawPoints()
    // Les flux sont des pixels (pas des éléments) : un canvas redimensionné est vide, on les redessine (sans recalcul)
    if (flowsLost && flowData.length > 0) paintFlows(true)
    if (flowsLost && crossPieces.length > 0) paintCross(true)
  }

  let bgDrawnAt = d3.zoomIdentity
  let pointsDrawnAt = d3.zoomIdentity
  let settleTimer = 0

  function cssFrom(drawn) {
    const k = transform.k / drawn.k
    const x = transform.x - drawn.x * k
    const y = transform.y - drawn.y * k
    if (k === 1 && x === 0 && y === 0) return ''
    return `translate(${offX * (1 - k) + scale * x}px, ${offY * (1 - k) + scale * y}px) scale(${k})`
  }

  function shiftCanvases() {
    if (bgEl) bgEl.style.transform = cssFrom(bgDrawnAt)
    if (canvasEl) canvasEl.style.transform = cssFrom(pointsDrawnAt)
    if (flowCanvasEl) flowCanvasEl.style.transform = cssFrom(flowPaintedAt)
    if (crossCanvasEl) crossCanvasEl.style.transform = cssFrom(crossPaintedAt)
    if (!settleTimer) settleTimer = setTimeout(settleCanvases, 100)
  }

  // Fond et stations : redessinés nets toutes les ~100 ms pendant un geste, et à la fin
  function settleCanvases() {
    clearTimeout(settleTimer)
    settleTimer = 0
    drawBackground()
    drawPoints()
  }

  function settleAll() {
    settleCanvases()
    if (flowData.length > 0 && transform.k === flowTransform.k) paintFlows(true)
    if (crossPieces.length > 0 && transform.k === flowTransform.k) paintCross(true)
  }

  function drawBackground() {
    if (bgDrawing || !bgCtx) return
    bgDrawing = true
    requestAnimationFrame(() => {
      bgDrawing = false
      if (!bgEl || !bgCtx) return // carte démontée avant ce dessin différé
      bgDrawnAt = transform
      bgEl.style.transform = ''
      const k = transform.k
      const unit = scale * k // une unité du tracé = `unit` pixels écran
      bgCtx.setTransform(1, 0, 0, 1, 0, 0)
      bgCtx.clearRect(0, 0, bgEl.width, bgEl.height)
      bgCtx.setTransform(ratio * unit, 0, 0, ratio * unit, ratio * (offX + scale * transform.x), ratio * (offY + scale * transform.y))

      const land = detailShown && landDetail2D ? landDetail2D : landBase2D
      bgCtx.fillStyle = MAP.land
      bgCtx.fill(land)
      bgCtx.lineWidth = 1 / unit
      bgCtx.strokeStyle = MAP.landStroke
      bgCtx.stroke(land)

      bgCtx.lineWidth = 0.5 / unit
      bgCtx.strokeStyle = MAP.border
      bgCtx.setLineDash([3 / unit, 2 / unit])
      bgCtx.stroke(borders2D)
      bgCtx.setLineDash([])
    })
  }

  const DETAIL_ZOOM = 6
  let coastBase = null
  let coastDetail = null
  let coastLoading = false
  let detailShown = false

  async function updateCoast() {
    const wantDetail = zoomK >= DETAIL_ZOOM
    if (wantDetail && coastDetail === null && !coastLoading) {
      coastLoading = true
      coastDetail = await (await fetch(coastUrl)).json()
      return updateCoast()
    }
    if (wantDetail && coastDetail === null) return
    if (wantDetail === detailShown) return
    detailShown = wantDetail
    if (wantDetail && landDetail2D === null) landDetail2D = new Path2D(path(coastDetail))
    drawBackground()
  }

  function landShape() {
    const land = feature(worldTopo, worldTopo.objects.land).features[0].geometry
    const parts = land.coordinates.filter(rings =>
      d3.geoArea({ type: 'Polygon', coordinates: rings }) < 2 * Math.PI)
    return { type: 'MultiPolygon', coordinates: parts }
  }

  onMount(() => {
    syncChoices() // choix retrouvés dans le navigateur
    const rect = svgEl.getBoundingClientRect()
    width = rect.width
    height = rect.height
    ratio = window.devicePixelRatio || 1

    projection = d3.geoMercator().fitExtent([[0, 0], [width, height]], BOUNDS)
    path = d3.geoPath(projection)

    svg = d3.select(svgEl).attr('viewBox', `0 0 ${width} ${height}`)
    const zoomGroup = svg.append('g')

    const coastKey = `${width}x${height}`
    let coast = coastCache.get(coastKey)
    if (!coast) {
      const base = landShape()
      coast = {
        coastBase: base,
        landBase2D: new Path2D(path(base)),
        borders2D: new Path2D(path(mesh(worldTopo, worldTopo.objects.countries, (a, b) => a !== b))),
      }
      coastCache.set(coastKey, coast)
    }
    coastBase = coast.coastBase
    landBase2D = coast.landBase2D
    borders2D = coast.borders2D
    bgCtx = bgEl.getContext('2d')

    hexLayer = zoomGroup.append('g')
      .attr('pointer-events', 'none')

    neighborLayer = zoomGroup.append('path')
      .attr('fill', MAP.radiusFill)
      .attr('stroke', MAP.radiusStroke)
      .attr('stroke-dasharray', '4 3')
      .attr('vector-effect', 'non-scaling-stroke')
      .attr('pointer-events', 'none')

    // Densité des arrivées : sous les flux, avec la même technique (calcul en pixels, déplacée pendant le zoom)
    arrivalLayer = svg.append('g')
      .attr('pointer-events', 'none')
    // La heatmap des croisements est une analyse à lire PAR-DESSUS les flux : calque SVG à part, au-dessus du canvas des flux
    const analysisSvg = d3.select(analysisSvgEl).attr('viewBox', `0 0 ${width} ${height}`)
    heatLayer = analysisSvg.append('g').attr('pointer-events', 'none')
    heatG = heatLayer.append('g')
    arrivalG = arrivalLayer.append('g')

    // Superposition : une couche de flux par choix (le groupe extérieur porte le mélange, l'intérieur se déplace avec le zoom)
    const defs = svg.append('defs')
    sideClipA = defs.append('clipPath').attr('id', 'side-clip-a').append('rect')
    sideClipB = defs.append('clipPath').attr('id', 'side-clip-b').append('rect')
    const outerA = svg.append('g').attr('clip-path', 'url(#side-clip-a)').attr('pointer-events', 'none')
    const outerB = svg.append('g').attr('clip-path', 'url(#side-clip-b)').attr('pointer-events', 'none')
    sideLayerA = outerA.append('g')
    sideLayerB = outerB.append('g')


    lassoLayer = analysisSvg.append('path') // pas dans le calque des flux : celui-ci est déplacé par CSS pendant un zoom
      .attr('fill', 'rgba(214, 39, 40, 0.08)')
      .attr('stroke', FLOWMAP_STROKE)
      .attr('stroke-dasharray', '5 4')
      .attr('pointer-events', 'none')

    ctx = canvasEl.getContext('2d')
    flowCtx = flowCanvasEl.getContext('2d')
    crossCtx = crossCanvasEl.getContext('2d')

    zoom = d3.zoom()
      .filter(event => !((event.shiftKey || lassoMode) && showFlowmaps && !neighborMode && !compare && event.type !== 'wheel') && (!event.ctrlKey || event.type === 'wheel') && !event.button)
      .scaleExtent([1, 256])
      .translateExtent([[0, 0], [width, height]])
      .on('zoom', event => {
        zoomGroup.attr('transform', event.transform)
        transform = event.transform
        zoomK = event.transform.k
        zoomed = transform.k !== 1 || transform.x !== 0 || transform.y !== 0
        lastZoomAt = performance.now()
        if (!applyingSync) onzoomed?.({ k: transform.k, x: transform.x, y: transform.y })
        moveFlowmap()
        shiftCanvases()
      })
      .on('end', () => {
        lastZoomAt = performance.now()
        settleAll() // fin du geste : fond, stations et flux nets
        // Carte qui suit l'autre (côte à côte) : l'autre envoie un geste par mouvement de souris, on attend la fin
        clearTimeout(endTimer)
        if (applyingSync) endTimer = setTimeout(afterMove, 200)
        else afterMove()
      })

    svg.call(zoom)
    svg.on('mousedown.lasso', lassoStart, true)
    svg.on('mousemove.tip', onMouseMove)
    svg.on('mouseleave.tip', () => { hovered = null; tip = null })
    svg.on('click.neighbor', onClick)

    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(svgEl)

    // Redessine aussi quand la densité de pixels change sans que la taille de la carte change
    let ratioQuery
    const watchRatio = () => {
      ratioQuery = window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`)
      ratioQuery.addEventListener('change', onRatioChange, { once: true })
    }
    const onRatioChange = () => {
      resize()
      watchRatio()
    }
    watchRatio()

    // Carte de la comparaison côte à côte : elle affiche un seul choix
    if (source) displaySource(source)

    return () => {
      observer.disconnect()
      ratioQuery?.removeEventListener('change', onRatioChange)
    }
  })

  function getResolution() {
    return Math.min(9, 2 + Math.floor(Math.log2(zoomK)))
  }

  function getPointRadius() {
    return Math.min(RADIUS_MAX, RADIUS * Math.pow(zoomK, 0.4)) / scale
  }

  let drawing = false

  function drawPoints() {
    if (drawing) return
    drawing = true
    requestAnimationFrame(() => {
      drawing = false
      if (!canvasEl || !ctx) return // carte démontée avant ce dessin différé
      pointsDrawnAt = transform
      canvasEl.style.transform = ''
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, canvasEl.width, canvasEl.height)
      if (switching) return // passage à un autre choix en cours : rien n'est dessiné
      paintPoints(ctx, ratio)
    })
  }

  // Dessine les stations dans `ctx` (le canvas de l'écran, ou le faux contexte de l'export SVG)
  function paintPoints(ctx, ratio) {
    const vb = visibleBox()
    const r = getPointRadius()
    const menuStations = new Set(flowMenu ? flowMenu.items.map(i => i.id) : [])

    const isVisible = (sx, sy, margin) =>
      sx >= vb.x0 - margin && sx <= vb.x1 + margin && sy >= vb.y0 - margin && sy <= vb.y1 + margin
    const circle = (x, y, radius) => {
      ctx.beginPath()
      ctx.arc(x, y, radius, 0, 2 * Math.PI)
    }
    const normalStroke = () => {
      ctx.lineWidth = STROKE / scale
      ctx.strokeStyle = POINT_STROKE
    }
    // une station qu'on doit voir même quand les autres sont cachées
    const isShown = id => chainStations.has(id) || menuStations.has(id) || (editing && flowByStation.has(id))
    // station de départ d'un flowmap : point gris avec un anneau
    const startPoint = (sx, sy, ringColor) => {
      ctx.fillStyle = FADED_POINT
      normalStroke()
      circle(sx, sy, r)
      ctx.fill()
      ctx.stroke()
      ctx.lineWidth = 2 / scale
      ctx.strokeStyle = ringColor
      circle(sx, sy, r * 1.8)
      ctx.stroke()
    }
    const neighborPoint = (sx, sy, weight, strokeColor) => {
      ctx.fillStyle = candidateColor(weight)
      ctx.lineWidth = 1.5 / scale
      ctx.strokeStyle = strokeColor
      circle(sx, sy, r * 1.3)
      ctx.fill()
      ctx.stroke()
    }

    ctx.setTransform(ratio * scale, 0, 0, ratio * scale, ratio * offX, ratio * offY)
    normalStroke()

    // Superposition : une couche par choix, avec ses voisins et ses stations de départ. Sinon, toutes les stations.
    let sides
    if (compare) {
      sides = [
        { clip: true, list: [], chain: sideChains.A, cands: sideCandidates.A, color: overlayColors === 'duo' ? duoColor('A') : sideColor('A') },
        { clip: true, list: [], chain: sideChains.B, cands: sideCandidates.B, color: overlayColors === 'duo' ? duoColor('B') : sideColor('B') },
      ]
    } else {
      sides = [{ clip: false, list: drawn, chain: [], cands: [] }]
    }

    for (const side of sides) {
      ctx.save()
      if (side.clip) {
        ctx.beginPath()
        ctx.rect(vb.x0 - r, vb.y0 - r, vb.x1 - vb.x0 + 2 * r, vb.y1 - vb.y0 + 2 * r)
        ctx.clip()
      }

      for (const p of side.list) {
        const sx = transform.x + p.x * transform.k
        const sy = transform.y + p.y * transform.k
        if (!isVisible(sx, sy, r)) continue
        if (hideObs && !isShown(p.d.id)) continue
        if (flowChain.length > 0 && !candidates.has(p.d.id) && !isShown(p.d.id)) continue
        ctx.globalAlpha = p.faded ? 0.2 : 1
        ctx.fillStyle = p.color
        circle(sx, sy, r)
        ctx.fill()
        ctx.stroke()
      }

      for (const c of side.cands) {
        const [sx, sy] = toScreen(c)
        if (!isVisible(sx, sy, 2 * r)) continue
        ctx.globalAlpha = 1
        neighborPoint(sx, sy, c.weight, side.color)
      }
      normalStroke()

      const seenStart = new Set()
      for (const e of side.chain) {
        if (seenStart.has(e.id)) continue
        seenStart.add(e.id)
        const [sx, sy] = toScreen(e.anchor)
        if (!isVisible(sx, sy, r)) continue
        ctx.globalAlpha = 1
        startPoint(sx, sy, side.color)
      }
      ctx.restore()
    }
    ctx.globalAlpha = 1

    if (showFlowmaps && !neighborMode && !compare) {
      for (const p of drawn) {
        const id = p.d.id
        if (!flowByStation.has(id) && !chainStations.has(id)) continue
        if (hideObs && !chainStations.has(id) && !(editing && flowByStation.has(id))) continue
        const sx = transform.x + p.x * transform.k
        const sy = transform.y + p.y * transform.k
        if (!isVisible(sx, sy, r)) continue

        // Anneau violet sur les stations à flowmap : retiré, on ne distingue plus les obs avec ou sans flowmap
        /*
        if (flowRecord === null || (editing && !chainStations.has(id))) {
          circle(sx, sy, r)
          ctx.lineWidth = 4.5 / scale
          ctx.strokeStyle = FLOW_AVAILABLE_HALO
          ctx.stroke()
          ctx.lineWidth = 2.2 / scale
          ctx.strokeStyle = FLOW_AVAILABLE
          ctx.stroke()
        }
        */
        // Station du flowmap affiché, ou de la ligne survolée dans le menu (en rouge)
        if (chainStations.has(id) || id === hoveredStation) {
          ctx.lineWidth = 2 / scale
          circle(sx, sy, r * 1.8)
          ctx.strokeStyle = id === hoveredStation ? FLOWMAP_STROKE : REF_STROKE
          ctx.stroke()
        }
        // Station du flowmap mis en valeur : double anneau
        if (highlightMode && focusRecord && flowChain.some(e => e.record === focusRecord && e.id === id)) {
          ctx.lineWidth = 3 / scale
          circle(sx, sy, r * 2.5)
          ctx.strokeStyle = '#4338ca'
          ctx.stroke()
        }
      }

      // Stations d'un flowmap affiché qui ne sont pas dans la liste des points dessinés
      const present = new Set(drawn.map(p => p.d.id))
      const done = new Set()
      for (const e of flowChain) {
        if (present.has(e.id) || done.has(e.id)) continue
        done.add(e.id)
        const [sx, sy] = toScreen(e.anchor)
        if (!isVisible(sx, sy, r)) continue
        startPoint(sx, sy, REF_STROKE)
      }
      normalStroke()
    }

    // Voisins possibles du flowmap affiché
    for (const found of candidates.values()) {
      if (found.lat == null) continue
      const [sx, sy] = toScreen(found)
      if (!isVisible(sx, sy, 2 * r)) continue
      neighborPoint(sx, sy, found.weight, '#222')
    }
    normalStroke()

    // Zone de croisements choisie
    if (crossZone && showCrossHeat && crossZone.chainKey === chainKeyNow) {
      const [sx, sy] = toScreen(crossZone)
      const edge = { lon: crossZone.lon + crossZone.radius_km / (111.2 * Math.cos(crossZone.lat * Math.PI / 180)), lat: crossZone.lat }
      const zoneRadius = Math.max(Math.abs(toScreen(edge)[0] - sx), 8)
      ctx.strokeStyle = '#ffffff'
      ctx.lineWidth = 5 / scale
      circle(sx, sy, zoneRadius)
      ctx.stroke()
      ctx.strokeStyle = '#d6249f'
      ctx.lineWidth = 2.5 / scale
      circle(sx, sy, zoneRadius)
      ctx.stroke()
      ctx.fillStyle = '#d6249f'
      circle(sx, sy, 3)
      ctx.fill()
    }

    // Station de référence (mode voisins)
    const refPoint = drawn.find(p => p.isRef)
    if (refPoint) {
      ctx.lineWidth = 2 / scale
      ctx.strokeStyle = REF_STROKE
      circle(transform.x + refPoint.x * transform.k, transform.y + refPoint.y * transform.k, r * 1.8)
      ctx.stroke()
    }
  }

  let pointsRequest = 0
  let hexRequest = 0

  async function loadPoints() {
    pointsRequest++
    const myRequest = pointsRequest

    const topLeft = projection.invert(transform.invert([0, 0]))
    const bottomRight = projection.invert(transform.invert([width, height]))

    const center = focus
    const active = neighborMode && center !== null

    if (![...topLeft, ...bottomRight].every(Number.isFinite)) return // projection dégénérée (carte de taille nulle)
    let newView
    if (active) {
      newView = { center_lat: center.lat, center_lon: center.lon, radius }
    } else {
      newView = { lat_max: topLeft[1], lon_min: topLeft[0], lat_min: bottomRight[1], lon_max: bottomRight[0] }
    }
    if (JSON.stringify(newView) !== JSON.stringify(view)) view = newView

    if (active && refDate === null) return

    const vb = visibleBox()
    const mx = (vb.x1 - vb.x0) / 2
    const my = (vb.y1 - vb.y0) / 2
    const loadTopLeft = projection.invert(transform.invert([vb.x0 - mx, vb.y0 - my]))
    const loadBottomRight = projection.invert(transform.invert([vb.x1 + mx, vb.y1 + my]))
    if (![...loadTopLeft, ...loadBottomRight].every(Number.isFinite)) return
    const stationsUrl = `${API}/stations?ranges=${ranges}&species=${species}&res=${getResolution()}`
      + `&lat_max=${loadTopLeft[1]}&lon_min=${loadTopLeft[0]}`
      + `&lat_min=${loadBottomRight[1]}&lon_max=${loadBottomRight[0]}`

    let points = []
    let neighbors = []
    if (active) {
      const neighborsUrl = `${API}/neighbors/${center.id}?ref=${refDate}&radius=${radius}&window=${windowDays}&species=${species}`
      const [r1, r2] = await Promise.all([fetch(stationsUrl), fetch(neighborsUrl)])
      points = await r1.json()
      neighbors = await r2.json()
    } else {
      const response = await fetch(stationsUrl)
      points = await response.json()
    }
    if (myRequest !== pointsRequest) return

    drawRadius(active ? center : null)

    const neighborIds = new Set(neighbors.map(d => d.id))
    const background = points.filter(d => !neighborIds.has(d.id))

    maxCount = d3.max(points, d => d.count) || 1
    // Superposition de stations : chaque côté a sa couleur unie (un nombre d'observations ne se lit pas en deux couches)
    const byCount = pointColorizer({ colorBy, colorValues, maxCount })
    const pointColor = d => sideTint ? (overlayColors === 'duo' ? duoColor(sideTint) : sideColor(sideTint)) : byCount(d)

    function makePoint(d, color, faded) {
      const [x, y] = projection([d.lon, d.lat])
      return { x, y, color, d, faded, isRef: active && d.id === center.id }
    }

    background.sort((a, b) => a.count - b.count)
    neighbors.sort((a, b) => b.gap - a.gap)

    drawn = [
      ...background.map(d => makePoint(d, active ? FADED_POINT : pointColor(d), active)),
      ...neighbors.map(d => makePoint(d, gapColor(d.gap, windowDays), false))
    ]

    quadtree = d3.quadtree().x(p => p.x).y(p => p.y).addAll(drawn)
    detailCache = new Map()
    hovered = null
    tip = null
    drawPoints()
  }

  async function loadHexagons() {
    hexRequest++
    const myRequest = hexRequest
    if (!showHex) {
      hexLayer.selectAll('path').remove()
      return
    }
    const url = `${API}/hexagons/${getResolution()}?ranges=${ranges}&species=${species}`
    const response = await fetch(url)
    const hexagons = await response.json()
    if (myRequest !== hexRequest) return
    const color = countColorScale(d3.max(hexagons, d => d.count))
    hexLayer.selectAll('path')
      .data(hexagons)
      .join('path')
      .attr('d', d => path({ type: 'Polygon', coordinates: [d.boundary] }))
      .attr('fill', d => color(d.count))
      .attr('fill-opacity', 0.6)
      .attr('stroke', MAP.hexStroke)
      .attr('stroke-width', 0.5)
      .attr('vector-effect', 'non-scaling-stroke')
  }
  $effect(() => {
    showHex
    if (hexLayer) untrack(() => loadHexagons())
  })

  $effect(() => {
    if (!showTips) tip = null
  })

  function deferHeavy(work) {
    pending++
    requestAnimationFrame(() => setTimeout(() => {
      try { work() } finally { pending-- }
    }, 0))
  }

  // Cases « arrival density » et « crossings » cochées ou décochées
  $effect(() => {
    showArrivals
    showCrossHeat
    if (ctx) untrack(() => deferHeavy(() => drawArrivals()))
  })

  // `theme` bascule les couleurs du module AVANT que les légendes (rendues à la volée) ne les lisent
  let theme = $derived.by(() => { setDark(dark); return dark })

  // Thème clair / sombre : on bascule les couleurs, puis on redessine ce qui est affiché
  $effect(() => {
    dark
    setDark(dark)
    if (!ctx) return
    untrack(() => {
      arrivalKey = ''
      neighborLayer.attr('fill', MAP.radiusFill).attr('stroke', MAP.radiusStroke)
      drawRadius(focus && neighborMode ? focus : null)
      drawBackground()
      recolorFlows()
      drawArrivals()
      drawSides()
      loadPoints()
      loadHexagons()
    })
  })

  // Comparaison : les choix affichés de chaque côté changent (ou le mode s'active / se désactive)
  $effect(() => {
    compare
    leftChoice
    rightChoice
    if (ctx) untrack(() => {
      if (!compare) {
        sideChains = { A: [], B: [] }
        drawSides()
        drawPoints()
        return
      }
      if (flowChain.length > 0) clearFlowmap()
      chooseSide('A', leftChoice)
      chooseSide('B', rightChoice)
    })
  })

  // Changement de thème : les flux de la superposition changent de couleur (calculs en mémoire)
  $effect(() => {
    theme
    overlayColors
    if (ctx && compare) untrack(() => { drawSides(); drawPoints() })
    if (ctx && sideTint) untrack(() => { recolorFlows(); loadPoints() })
  })

  // La zone de croisements est dessinée avec les points : quand elle change (effacée depuis le panneau), on redessine
  $effect(() => {
    crossZone
    showCrossHeat
    if (ctx) untrack(() => drawPoints())
  })

  // Comparaison côte à côte : cette carte suit le zoom et le déplacement de l'autre, et affiche son propre choix
  let applyingSync = false
  let endTimer
  function afterMove() {
    updateCoast()
    if (flowChain.length > 0) drawFlowmap(true)
    else drawArrivals()
    if (compare) drawSides()
    loadPoints()
    loadHexagons()
  }
  $effect(() => {
    const t = syncTransform
    if (!t || !svg || !zoom) return
    untrack(() => {
      if (Math.abs(t.k - transform.k) < 1e-6 && Math.abs(t.x - transform.x) < 0.5 && Math.abs(t.y - transform.y) < 0.5) return
      applyingSync = true
      try { svg.call(zoom.transform, d3.zoomIdentity.translate(t.x, t.y).scale(t.k)) } finally { applyingSync = false }
    })
  })

  $effect(() => {
    source
    if (ctx && source) untrack(() => displaySource(source))
    else if (ctx && legendSide) untrack(() => clearFlowmap()) // côté « stations seulement » : plus de flowmaps
  })

  // Superposition activée / désactivée, ou thème changé : mélange des couches et points de départ
  $effect(() => {
    compare
    theme
    if (ctx) untrack(() => { updateSideClips(); drawPoints() })
  })

  // Entrée / sortie du mode « modifier » : les points disponibles apparaissent ou disparaissent
  $effect(() => {
    editing
    if (ctx) untrack(() => drawPoints())
  })

  // Mise en valeur activée ou désactivée
  $effect(() => {
    highlightMode
    if (!highlightMode && focusRecord) focusRecord = null
    if (flowCtx) untrack(() => { recolorFlows(); drawPoints() })
  })

  // Fusion en un seul flowmap activée ou désactivée : on recalcule les flux
  $effect(() => {
    mergeFlows
    showCrossHeat
    // Le regroupement dépend du rayon et de la fenêtre : on attend que le curseur se stabilise avant de recalculer
    if (mergeFlows && !showCrossHeat) { flowRadius; flowWindow }
    if (!flowCtx || untrack(() => flowChain.length < 2)) return
    const t = setTimeout(() => untrack(() => drawFlowmap()), 600)
    return () => clearTimeout(t)
  })

  // Couleur des flux : couleur unique, croisements ou temps (on recolore sans recalculer)
  $effect(() => {
    monoFlows
    showCrossings
    crossMin
    if (flowCtx) untrack(() => deferHeavy(() => recolorFlows()))
  })

  $effect(() => {
    flowRadius
    flowWindow
    species
    showFlowNeighbors
    if (ctx) untrack(() => scheduleCandidates())
  })

  $effect(() => {
    showFlowmaps
    ranges
    species
    neighborMode
    if (!ctx) return
    untrack(() => {
      if (!showFlowmaps || neighborMode) clearFlowmap()
      if (showFlowmaps && !neighborMode) loadFlowList()
      else drawPoints()
    })
  })

  $effect(() => {
    ranges
    colorBy
    species
    neighborMode
    focus
    refDate
    radius
    windowDays
    if (hexLayer) {
      untrack(() => {
        loadPoints()
        loadHexagons()
      })
    }
  })
</script>

<svelte:window onkeydown={onEscape} />

<div class="map-wrapper" class:lasso={lassoMode && showFlowmaps && !neighborMode && !compare && !readonly} class:picking={crossPick} class:overlay-top={overlayTop} class:clipped={clipLeft !== null}>
  <!-- Le découpage est posé directement sur chaque élément (pas par une variable CSS sur le conteneur : elle serait héritée
       par les dizaines de milliers de tracés, dont le style serait recalculé à chaque mouvement de la barre) -->
  {#if clipLeft !== null}<div class="sea" style="clip-path: inset(0 0 0 {clipLeft}%)"></div>{/if}
  <canvas bind:this={bgEl} style={clipLeft !== null ? `clip-path: inset(0 0 0 ${clipLeft}%)` : ''}></canvas>
  <svg bind:this={svgEl} style={clipLeft !== null ? `clip-path: inset(0 0 0 ${clipLeft}%)` : ''}></svg>
  <canvas bind:this={flowCanvasEl} class="flow-canvas" style={(clipLeft !== null ? `clip-path: inset(0 0 0 ${clipLeft}%);` : '') + (showCrossHeat ? 'visibility: hidden;' : '')}></canvas>
  <!-- Heatmap des croisements : par-dessus les flux (qui gardent leurs couleurs) -->
  <svg bind:this={analysisSvgEl} class="analysis-svg" style={clipLeft !== null ? `clip-path: inset(0 0 0 ${clipLeft}%)` : ''}></svg>
  <!-- Croisements des flux (tronçons colorés) sur un canvas à part, déplacé par CSS (calque GPU) pendant un zoom ou un déplacement ;
       il n'est pas coupé à son cadre, pour que les tracés qui entrent dans la vue restent visibles -->
  <canvas bind:this={crossCanvasEl} class="cross-canvas" style={clipLeft !== null ? `clip-path: inset(0 0 0 ${clipLeft}%)` : ''}></canvas>
  <canvas bind:this={canvasEl} style={clipLeft !== null ? `clip-path: inset(0 0 0 ${clipLeft}%)` : ''}></canvas>
  {#if flowMenu}
    <div class="flow-menu" style="left: {flowMenu.x}px; top: {flowMenu.y}px">
      <div class="flow-menu-title">
        {flowMenu.items.length} flowmaps nearby
        <button type="button" class="close" aria-label="Close" onclick={closeFlowMenu}>×</button>
      </div>
      <ul>
        {#each flowMenu.items as item}
          {@const match = matchFor(item)}
          <li>
            <button type="button" class:match onclick={() => chooseFlowmap(item)}
              onmouseenter={() => hoverFlowItem(item)} onmouseleave={() => hoverFlowItem(null)}
              style={match ? `border-left-color: ${candidateColor(match.weight)}` : ''}>
              <span class="date">{item.date ?? 'No date'}</span>
              <span class="species">{item.species}</span>
              <span class="station">{item.station}</span>
              {#if match}
                <span class="match-label">Neighbor of the displayed flowmap · click to add it</span>
              {/if}
            </button>
          </li>
        {/each}
      </ul>
    </div>
  {/if}
  {#if tip}
    <div class="tip" style="left: {tip.x + 12}px; top: {tip.y + 12}px">
      <strong>{tip.count} observation{tip.count > 1 ? 's' : ''}</strong>
      {#if tip.name}<div class="name">{tip.name}</div>{/if}
      {#each tip.lines as line}
        <div>{line}</div>
      {/each}
    </div>
  {/if}
  {#if blocked}<div class="veil" role="status"><div class="veil-box">
      <span class="spinner big"></span>
      Loading…
    </div></div>{/if}
  {#if pending > 0 && !legendSide && (readonly || compare)}
    <div class="loading" role="status"><span class="spinner"></span>Loading…</div>
  {/if}
  {#key theme}
  {#if !legendHidden}
  <div class="legends" class:right={legendSide === 'right'} class:blocked>
    {#if legendRows}
      <!-- Superposition : une seule légende pour les deux côtés (fournie par l'application) -->
      {#each legendRows as row}
        <div class="legend">
          <span class="title" style="color: {row.color}; font-weight: bold">{row.side}</span>
          <span class="val">{#if row.dot}<i class="dot" style="background: {row.color}"></i>{/if}{row.label}</span>
        </div>
        {#if row.gradient}
          <div class="legend">
            <span class="title">Time · {row.side}</span>
            <span class="lo">start</span>
            <div class="bar" style="background: {row.gradient}"></div>
            <span>end</span>
          </div>
        {/if}
      {/each}
    {:else}
    {#if title}
      <div class="legend">
        <span class="title">Choice</span>
        <span class="val">{title}</span>
      </div>
    {/if}
    {#if compare}
      {#each [0, 1] as k}
        <!-- superposition : une échelle de temps par choix, de sa couleur (départ) vers le blanc (fin) -->
        {#if overlayColors === 'duo'}
          <div class="legend">
            <span class="title">{sideLabels[k].split(' · ').slice(0, 2).join(' · ') || 'None'}</span>
            <span class="val"><i class="dot" style="background: {duoColor(k === 0 ? 'A' : 'B')}"></i>{sideLabels[k].split(' · ').slice(2).join(' · ')}</span>
          </div>
        {:else}
          <div class="legend">
            <span class="title">{sideLabels[k].split(' · ').slice(0, 2).join(' · ') || 'None'}</span>
            <span class="lo">start</span>
            <div class="bar" style="background: {sideGradient(k === 0 ? 'A' : 'B')}"></div>
            <span>end</span>
          </div>
        {/if}
      {/each}
    {:else if sideTint && flowShown}
      {#if overlayColors === 'duo'}
        <div class="legend">
          <span class="title">Flowmaps</span>
          <span class="val"><i class="dot" style="background: {duoColor(sideTint)}"></i>one color for this side</span>
        </div>
      {:else}
        <div class="legend">
          <span class="title">Days since 1st observation</span>
          <span class="lo">0</span>
          <div class="bar" style="background: {sideGradient(sideTint)}"></div>
          <span>{flowMaxTime}</span>
        </div>
      {/if}
    {:else if sideTint && !flowShown}
      <div class="legend">
        <span class="title">Stations</span>
        <span class="val"><i class="dot" style="background: {overlayColors === 'duo' ? duoColor(sideTint) : sideColor(sideTint)}"></i>one color for this side</span>
      </div>
    {:else if flowShown && showCrossHeat}
      <!-- vue Heatmap : les flowmaps ne sont pas dessinés, seule la légende de la heatmap suit -->
    {:else if flowShown && showCrossings}
      <!-- couleurs des flux = croisements : légende plus bas -->
    {:else if flowShown && monoFlows}
      <div class="legend">
        <span class="title">Flowmaps</span>
        <span class="swatch"><i style="background: {FLOW_MONO}"></i>single color</span>
      </div>
    {:else if flowShown}
      <div class="legend">
        <span class="title">Days since 1st observation</span>
        <span class="lo">0</span>
        <div class="bar" style="background: {flowGradient()}"></div>
        <span>{flowMaxTime}</span>
      </div>
    {/if}
    {#if highlightMode && focusInfo}
      <div class="legend">
        <span class="title">Highlighted flowmap</span>
        <span class="val">{focusInfo.date ?? 'No date'} · {focusInfo.species}</span>
      </div>
      <div class="legend">
        <span class="title">Crossings with the others</span>
        <span class="lo">2</span>
        <div class="bar" style="background: {crossingGradient()}"></div>
        <span>{Math.max(crossMax, 3)} flowmaps</span>
      </div>
    {:else if highlightMode && flowShown && flowChain.length > 1}
      <div class="legend">
        <span class="title">Highlight</span>
        <span class="val">click a station with a {dark ? 'white' : 'black'} ring</span>
      </div>
    {/if}
    {#if showCrossings && analysisShown && !(highlightMode && focusInfo)}
      <div class="legend">
        <span class="title">Flowmap crossings</span>
        <span class="lo">{crossMin}</span>
        <div class="bar" style="background: {crossingGradient()}"></div>
        <span>{Math.max(crossMax, crossMin)} flowmaps</span>
      </div>
    {/if}
    {#if showCrossHeat && analysisShown}
      <div class="legend">
        <span class="title">Crossing density</span>
        <span class="lo">low</span>
        <div class="bar" style="background: {crossingHeatGradient()}"></div>
        <span>high</span>
      </div>
    {/if}
    {#if showArrivals && analysisShown}
      <div class="legend">
        <span class="title">Arrival density</span>
        <span class="lo">low</span>
        <div class="bar" style="background: {arrivalGradient()}"></div>
        <span>high</span>
        <span class="swatch extra"><i style="background: {arrivalColor(0.3)}; border-radius: 50%"></i>isolated end</span>
      </div>
    {/if}
    {#if candidateCount > 0}
      <div class="legend">
        <span class="title">{candidateCount} possible matches</span>
        <span class="lo">weak</span>
        <div class="bar" style="background: {candidateGradient()}"></div>
        <span>strong</span>
      </div>
    {/if}
    {#if compare || flowShown || sideTint}
      <!-- flowmaps affichés : les stations sont masquées (sauf les voisins, qui ont leur propre légende) -->
    {:else if neighborMode && focus}
      <div class="legend">
        <span class="title">Gap to reference date</span>
        <span class="lo">0 d</span>
        <div class="bar" style="background: {gapGradient(windowDays)}"></div>
        <span>± {windowDays} d</span>
      </div>
    {:else if colorBy !== null}
      <div class="legend">
        {#if colorBy === 'selection'}
          <span class="title">Selections</span>
          <span class="swatches">
            {#each selectionLabels as text, i}
              <span class="swatch"><i style="background: {selectionColor(i)}"></i>{text}</span>
            {/each}
          </span>
        {:else}
          <span class="title">{colorBy === 'month' ? 'Month' : 'Year'}</span>
          <span class="lo">{valueName(colorValues[0])}</span>
          <div class="bar" style="background: {categoryGradient(colorBy)}"></div>
          <span>{valueName(colorValues[colorValues.length - 1])}</span>
        {/if}
      </div>
    {:else}
      <div class="legend">
        <span class="title">Observations per station</span>
        <span class="lo">0</span>
        <div class="bar" style="background: {countGradient()}"></div>
        <span>{maxCount}</span>
      </div>
    {/if}
    {/if}
  </div>
  {/if}
  {/key}
</div>

<style>
  .map-wrapper {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 300px;
    background: var(--sea);
    overflow: hidden;
    contain: layout paint;
    /* Glisser pour déplacer la carte ne doit pas sélectionner le texte ni les éléments de la page */
    user-select: none;
    -webkit-user-select: none;
    -webkit-touch-callout: none;
  }
  canvas,
  svg {
    -webkit-user-drag: none;
  }
  .tip {
    position: absolute;
    pointer-events: none;
    padding: 4px 8px;
    background: rgba(30, 30, 30, 0.9);
    color: #fff;
    font-size: 12px;
    z-index: 2;
  }
  .flow-menu {
    position: absolute;
    z-index: 3;
    width: 240px;
    max-height: 260px;
    display: flex;
    flex-direction: column;
    background: var(--overlay-strong);
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25);
    font-size: 12px;
  }
  .flow-menu-title {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 8px;
    font-weight: bold;
    border-bottom: 1px solid var(--border);
  }
  .flow-menu .close {
    width: auto;
    padding: 0 4px;
    background: none;
    color: var(--text);
    font-size: 16px;
    border: none;
    cursor: pointer;
  }
  .flow-menu ul {
    list-style: none;
    margin: 0;
    padding: 0;
    overflow-y: auto;
  }
  .flow-menu li button {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    width: 100%;
    padding: 5px 8px;
    border: none;
    border-bottom: 1px solid var(--border-2);
    background: none;
    color: var(--text);
    text-align: left;
    cursor: pointer;
  }
  .flow-menu li button:hover {
    background: var(--hover);
  }
  .flow-menu li button.match {
    border-left: 4px solid;
    background: var(--match-bg);
  }
  .flow-menu .match-label {
    margin-top: 2px;
    color: var(--match-text);
    font-size: 11px;
    font-weight: bold;
  }
  .flow-menu .date {
    font-weight: bold;
  }
  .flow-menu .station {
    color: var(--faint);
    font-size: 11px;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .tip .name {
    opacity: 0.7;
    font-size: 11px;
  }
  /* Indicateur de chargement : en haut à droite de la carte */
  .loading {
    position: absolute;
    top: 10px;
    right: 10px;
    z-index: 4;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 5px 10px;
    border-radius: 14px;
    background: var(--overlay-strong);
    color: var(--text);
    font-size: 12px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
    pointer-events: none;
  }
  /* Voile pendant un chargement : léger, il laisse passer la molette et le glisser (zoom, déplacement) */
  .veil {
    position: absolute;
    inset: 0;
    z-index: 3;
    background: rgba(128, 128, 128, 0.45);
    backdrop-filter: grayscale(1) blur(1px);
    cursor: progress;
    pointer-events: none;
    animation: veil-in 0.3s ease-out;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .legends.blocked { opacity: 0.4; filter: grayscale(1); transition: opacity 0.3s; }
  @keyframes veil-in { from { opacity: 0; } to { opacity: 1; } }
  .veil-box {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 20px;
    border-radius: 12px;
    background: var(--overlay-strong);
    color: var(--text);
    font-size: 15px;
    font-weight: bold;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
  }
  .spinner.big { width: 22px; height: 22px; border-width: 3px; }
  .spinner {
    width: 12px;
    height: 12px;
    border: 2px solid var(--border);
    border-top-color: #ff7f66;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to { transform: rotate(360deg); }
  }
  /* Toutes les légendes dans un seul bandeau compact : une ligne par légende, en 4 colonnes alignées
     (titre | valeur min | barre de couleur | valeur max), donc les barres sont les unes sous les autres */
  .legends {
    z-index: 8; /* au-dessus de la barre de comparaison et de la carte voisine */
    position: absolute;
    left: 10px;
    bottom: 10px;
    display: grid;
    grid-template-columns: 150px auto 90px auto;
    align-items: center;
    column-gap: 6px;
    row-gap: 3px;
    max-width: 85%;
    padding: 4px 8px;
    background: var(--overlay);
    font-size: 11px;
  }
  .legend {
    display: contents;
  }
  .legend .title {
    color: var(--muted);
  }
  .legend .lo {
    text-align: right;
  }
  .legend > .swatch,
  .legend > .val,
  .legend .swatches {
    grid-column: 2 / -1;
  }
  .map-wrapper.lasso :global(svg), .map-wrapper.picking :global(svg) { cursor: crosshair; }
  /* Carte du dessus d'une superposition : pas de fond, seuls ses flux et ses stations se mélangent à la carte du dessous */
  .map-wrapper.overlay-top { background: transparent; }
  /* Carte de droite du curseur : seul son contenu (fond, carte, points, flux) est découpé par la barre ; légendes,
     indicateur de chargement et menus restent entiers et peuvent passer par-dessus la barre */
  .map-wrapper.clipped { background: transparent; }
  /* Le cadre entier couvrirait la carte de gauche : seul le calque SVG (découpé, donc cliquable seulement à droite de la barre) reçoit la souris */
  .map-wrapper.clipped { pointer-events: none; }
  .map-wrapper.clipped > svg { pointer-events: auto; }
  .map-wrapper > .sea {
    position: absolute;
    inset: 0;
    background: var(--sea);
  }
  .map-wrapper.overlay-top canvas:first-of-type { display: none; }
  .legends.right { left: auto; right: 10px; }
  .legend .val {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--text);
  }
  .legend .dot {
    display: inline-block;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    margin-right: 5px;
  }
  .swatches {
    display: flex;
    flex-wrap: wrap;
    gap: 2px 8px;
  }
  .swatch {
    display: flex;
    align-items: center;
    gap: 3px;
  }
  .swatch i {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    border: 1px solid var(--muted);
  }
  .bar {
    width: 90px;
    height: 8px;
  }
  svg,
  canvas {
    position: absolute;
    width: 100%;
    height: 100%;
  }
  canvas {
    pointer-events: none;
    transform-origin: 0 0;
    will-change: transform;
  }
  /* Calque des flux : jamais cliquable, déplacé par CSS depuis son coin haut gauche */
  svg.analysis-svg,
  .map-wrapper.clipped > svg.analysis-svg {
    pointer-events: none;
  }
</style>