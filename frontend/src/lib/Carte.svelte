<script module>
  // Fonds de carte déjà tracés (terres et frontières), partagés entre toutes les cartes de même taille :
  // une comparaison monte deux cartes, qui ne refont pas deux fois le tracé des côtes (le plus lourd à l'ouverture)
  const coastCache = new Map()
</script>

<script>
  import { onMount, untrack } from 'svelte'
  import { API_URL } from './config.js'
  import * as d3 from 'd3'
  import { feature, mesh } from 'topojson-client'
  import { SvgContext, buildParts } from './exportMap.js'
  import worldTopo from 'world-atlas/countries-10m.json'
  import coastUrl from '../assets/med-coast.json?url'
  import {
    MAP, setDark, sideColor, duoColor, sideTimeColor, sideGradient, FLOW_AVAILABLE, FLOW_AVAILABLE_HALO, FADED_POINT, POINT_STROKE, REF_STROKE, FLOWMAP_STROKE, selectionColor, categoryColor, gapColor,
    pointColorizer, arrivalColor, arrivalGradient, crossingColor, crossingGradient, crossingHeatColor, crossingHeatGradient, FLOW_MONO, FLOW_NEUTRAL, flowTimeColor, flowGradient, candidateColor, candidateGradient, countGradient, categoryGradient, gapGradient, countColorScale
  } from './colors.js'

  const API = API_URL
  const BOUNDS = { type: 'MultiPoint', coordinates: [[-10, 28], [41, 48.5]] }
  const RADIUS = 2.6
  const RADIUS_MAX = 9
  const STROKE = 0.5

  let { showHex = false, showFlowmaps = false, showArrivals = false, compare = false, compareMode = 'overlay', overlayColors = 'scale', sideTint = '', overlayTop = false, clipLeft = null, highlightMode = false, legendRows = null, legendHidden = false, graphVersion = 'v3', lassoMode = $bindable(false), crossPick = $bindable(false), crossZone = $bindable(null), source = null, legendSide = '', syncTransform = null, onzoomed = null, readonly = false, title = '', leftChoice = -1, rightChoice = -1, sideLabels = ['', ''], showFlowNeighbors = false, dark = false, showCrossings = false, showCrossHeat = false, crossMin = 2, monoFlows = false, mergeFlows = false, flowRadius = 20, flowWindow = 7, showTips = false, colorBy = null, colorValues = [], selectionLabels = [], ranges = '',
      view = $bindable(null), species = '', neighborMode = false, radius = 50, windowDays = 30, refDate = null,
      focus = $bindable(null), flowList = $bindable([]), candidateCount = $bindable(0), flowTotal = $bindable(0), flowAll = $bindable(false), flowBusy = $bindable(false), flowProgress = $bindable(0), flowAllCount = $bindable(0), choiceList = $bindable([]), activeChoice = $bindable(-1), zoomed = $bindable(false), loading = $bindable(false), blocked = $bindable(false), editing = $bindable(false), choiceModified = $bindable(false), flowAllKind = $bindable('month'), flowNotice = $bindable('') } = $props()

  // Actions appelées depuis le panneau de gauche (App.svelte)
  export function exitFlowmap() { clearFlowmap() }
  export function removeLast() { removeLastFlowmap() }
  export function removeOne(record) { removeFlowmap(record) }
  export function saveChoice(overwrite = false) { storeChoice(overwrite) }
  // Mode « modifier » : affiche les points disponibles pour ajouter ou retirer des flowmaps de la sélection
  // Annule les modifications : remet la sélection telle qu'elle a été enregistrée (le mode « modifier » reste actif)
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
  export function clearChoices() { choices = []; syncChoices(); activeChoice = -1; persistChoices() }
  export function showAll() { showAllFlowmaps() }
  // Entrées (flowmaps) d'un choix enregistré : sert à alimenter les cartes de la comparaison
  export function getChoiceEntries(i) { return choices[i] ? choices[i].entries.map(e => ({ ...e })) : null }
  // Revient à la vue de départ (toute la Méditerranée)
  // Export de la carte telle qu'affichée : { width, height, rect, defs, map, legend }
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
  export const MAX_ALL_FLOWMAPS = Infinity

  // Flowmaps : numéro de station -> liste de ses flowmaps (observation, date, espèce).
  // Un clic sur la carte propose les flowmaps des stations proches du clic dans un menu (`flowMenu`).
  // Un clic choisit les stations à moins de FLOW_CLICK_RADIUS pixels ; entre ce rayon et FLOW_NEAR_MISS_RADIUS, c'est un
  // « presque » : on ne fait rien (un clic dans le vide, lui, efface l'affichage)
  const FLOW_CLICK_RADIUS = 22
  // Heatmap des croisements : par-dessus les flux (qui gardent leurs couleurs), un peu translucide pour les laisser voir
  const HEAT_FILL_OPACITY = 0.5
  const FLOW_NEAR_MISS_RADIUS = 40
  let flowByStation = new Map()
  // Tous les flowmaps (toutes périodes, espèce choisie) : un voisin peut avoir son flowmap hors de la période affichée
  let flowByStationAll = new Map()
  let allListSpecies = null
  let flowRecord = null
  let hoveredStation = null
  let flowMenu = $state(null)

  // Chaîne de flowmaps : le premier choisi, puis les voisins qu'on lui ajoute. Chaque entrée garde son
  // décalage en jours (`offset`) par rapport au premier, pour que la couleur du temps continue d'un flowmap à l'autre.
  let flowChain = []
  let chainStations = new Set()
  let chainToken = 0

  // Stations qui pourraient correspondre au flowmap affiché (numéro de station -> poids du flux)
  let candidates = new Map()
  let candidateRequest = 0
  let candidateTimer

  // Voisins de TOUS les flowmaps de la chaîne : pour chaque station, la liste de ses correspondances
  // (avec le décalage en jours du flowmap parent), pour pouvoir ajouter un voisin de n'importe quel maillon.
  // Voisins déjà demandés (flowmap + réglages -> liste), pour ne pas redemander au serveur à chaque bascule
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

  // Un voisin n'est proposé que s'il a un flowmap à l'une des dates de correspondance : c'est ce flowmap que le clic ajoute
  // (beaucoup d'observations voisines n'ont pas de graphe : pas de trajectoires simulées, ou génération échouée)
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
    // Les filtres ont changé : un lasso n'a plus de sens (on l'efface), la vue « tout le mois » est recalculée
    // Un choix enregistré (ou une carte de comparaison) ne dépend pas des filtres : on n'y touche pas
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
    // Stations cliquables : sans flowmap affiché, celles des flowmaps de la période ; avec un flowmap affiché, ses
    // stations et ses voisins (qui peuvent avoir leur flowmap hors de la période de la heatmap)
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
    // Un point peut être dessiné ailleurs que sur la position exacte de sa station (points regroupés quand on est
    // dézoomé) : on mesure la distance à l'endroit où il est dessiné ET à la position réelle, et on garde la plus proche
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

  // Clic sur la carte : un seul flowmap proche -> on l'affiche, plusieurs -> menu pour choisir
  // Ajoute des flowmaps à la sélection affichée (mode « modifier ») : décalage 0, chacun avec sa propre échelle de temps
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
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    flowAllCount = flowChain.length
    flowNotice = ''
    syncChainList()
    updateModified()
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  // Avec un lasso, un clic sur une station sélectionnée la retire de la sélection ; un clic dans le vide ne fait rien
  function removeFromSelection(records) {
    flowChain = flowChain.filter(e => !records.includes(e.record))
    if (flowChain.length === 0) {
      clearFlowmap()
      return
    }
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    flowAllCount = flowChain.length
    flowMenu = null
    syncChainList()
    updateModified()
    loadCandidates()
    drawFlowmap()
    drawPoints()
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
  function syncChainList() {
    flowList = flowChain.map(e => ({ record: e.record, date: e.date, species: e.species }))
  }

  // Nombre de chargements ou de calculs en cours (graphes, voisins, liste des flowmaps, flux) : > 0 = on affiche l'indicateur
  let pending = $state(0)
  let lastZoomAt = -1e9 // dernier mouvement de zoom ou de déplacement (ms)
  let dataLoads = $state(0) // chargements de données seulement (pas les redessins du zoom) : ce sont eux qui bloquent la carte

  // Mode comparaison : la carte est coupée par une barre ; à gauche les points de la période A, à droite ceux de B
  $effect(() => { loading = pending > 0 })
  // Chargement un peu long (plus de 300 ms) : la carte est voilée et ses clics sont bloqués (zoom et déplacement restent
  // possibles) ; les chargements très courts ne font pas clignoter le voile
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

  // Cache des graphes de flowmap (identifiant -> promesse du graphe), partagé par tout le composant : un flowmap n'est
  // chargé et gardé en mémoire qu'une fois, et on jette les plus anciens au-delà de MAX_GRAPHS.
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

  // Choix mémorisés : un choix ne contient QUE les observations choisies (identifiant de flowmap, station, date,
  // espèce, décalage de temps), jamais les graphes : on les retrouve dans le cache ou sur le serveur quand on affiche
  // le choix. Pour pouvoir alterner entre plusieurs sélections et les comparer, et les retrouver après un rechargement.
  const STORAGE_KEY = 'meduses-choices'

  function loadStoredChoices() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
      return Array.isArray(saved) ? saved : []
    } catch {
      return []
    }
  }

  function persistChoices() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(choices)) } catch {}
  }

  let choices = loadStoredChoices()

  function syncChoices() {
    choiceList = choices.map((c, i) => ({ name: `Choice ${i + 1}`, count: c.entries.length, kind: c.all ? c.kind : 'chain', period: c.period }))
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
      activeChoice = choices.length - 1
    }
    syncChoices()
    persistChoices()
    choiceModified = false
  }

  // Dès qu'on passe à un autre choix, on retire l'ancien affichage (flux, calques et points) plutôt que de laisser
  // croire qu'il s'agit du nouveau choix pendant le chargement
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

  // Affiche une liste de flowmaps fournie par l'application (carte d'une comparaison) : même affichage qu'un choix
  // enregistré, mais sans toucher à la liste des choix ni au stockage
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

  // Supprimer le choix affiché : on bascule sur un autre choix (le suivant, ou le précédent si c'était le dernier)
  // et on l'affiche ; s'il n'en reste aucun, on quitte l'affichage
  function deleteChoice(i) {
    const wasActive = activeChoice === i
    choices.splice(i, 1)
    if (wasActive) activeChoice = -1
    else if (activeChoice > i) activeChoice--
    syncChoices()
    persistChoices()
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

  // Une ligne du menu est « visée » si son observation est l'une de celles qui correspondent
  // (même station et même date) au flowmap affiché : on renvoie alors les infos de correspondance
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

  // Retire le dernier flowmap ajouté à la chaîne (le dernier qui reste redevient celui des candidats)
  // Retire n'importe quel flowmap de la chaîne (le premier compris). Les décalages en jours des autres ne changent pas,
  // sauf si le plus ancien a disparu : on les recale pour que le temps recommence à 0 (couleurs et légende).
  function removeFlowmap(record) {
    const i = flowChain.findIndex(e => e.record === record)
    if (i < 0) return
    if (flowChain.length <= 1) {
      clearFlowmap()
      return
    }
    flowChain.splice(i, 1)
    const base = Math.min(...flowChain.map(e => e.offset))
    if (base > 0) for (const e of flowChain) e.offset -= base
    syncChainList()
    updateModified()
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    flowMenu = null
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function removeLastFlowmap() {
    if (flowChain.length <= 1) {
      clearFlowmap()
      return
    }
    flowChain.pop()
    syncChainList()
    updateModified()
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    flowMenu = null
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function clearFlowmap() {
    flowMenu = null
    hoveredStation = null
    resetChain()
    if (flowCtx) drawFlowmap()
    loadCandidates()
    if (ctx) drawPoints()
  }

  // Les flux sont calculés en pixels écran (leur épaisseur est en pixels) : on projette
  // les nœuds, on applique le zoom courant, puis on calcule et on dessine dans une couche
  // qui ne zoome pas. À chaque fin de zoom, on recalcule.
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
  // Le placement d'un flowmap ne dépend que de l'échelle (zoom, taille de la carte), pas de la position : après un simple
  // déplacement, on garde les flux déjà calculés et on les décale (aucun recalcul)
  function cachedFlows(key, current) {
    const hit = flowCache.get(key)
    if (!hit) return null
    flowCache.delete(key) // le plus récemment utilisé passe en dernier
    const dx = current.x - hit.x
    const dy = current.y - hit.y
    if (dx === 0 && dy === 0) return hit.flows
    return hit.flows.map(f => ({ ...f, points: f.points.map(p => ({ ...p, point: [p.point[0] + dx, p.point[1] + dy] })) }))
  }
  // Le départ du modèle est arrondi à sa grille : on le ramène sur la station, puis ce décalage
  // diminue avec le temps (plein au jour 0, nul au bout de FLOW_FADE_DAYS jours).
  const FLOW_FADE_DAYS = 10
  let flowTransform = d3.zoomIdentity
  let flowRequest = 0

  // Arrivées : les extrémités (nœuds `end`) de tous les flowmaps affichés, regroupées en courbes de niveau.
  // Chaque extrémité compte autant que son nombre de trajectoires. Comme pour les flux, le calcul se fait en
  // pixels écran (le regroupement garde la même finesse à l'écran quel que soit le zoom), puis la couche suit
  // le zoom en attendant le recalcul de la fin du geste.
  const ARRIVAL_BANDWIDTH = 12
  const ISOLATED_DISTANCE = 24
  // Une extrémité isolée garde la taille de sa tache (celle du contour extérieur), en une seule teinte unie
  const ISOLATED_RADIUS = 18
  const ISOLATED_LEVEL = 0.3
  const ARRIVAL_LEVELS = [0.05, 0.3, 0.65]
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
    if (showCrossHeat) drawCrossHeat(current, vb)
    if (showArrivals) drawArrivalShapes(current, vb)
  }

  // Croisements : endroits où le tracé d'un flowmap en coupe un autre, calculés sur les arêtes des graphes en
  // latitude / longitude (indépendamment du zoom). Deux arêtes de flowmaps différents se croisent quand leurs
  // segments se coupent réellement (test d'intersection de deux segments, aucune tolérance de distance).
  // Pour chaque arête on garde les points d'intersection (position t de 0 à 1 le long de l'arête), regroupés quand
  // ils sont presque au même endroit, avec le nombre de flowmaps différents qui passent là (le sien compris).
  const CROSS_BUCKET = 0.02 // degrés : cases qui servent seulement à limiter les paires d'arêtes à tester
  const CROSS_SKIP_DAYS = 3
  const CROSS_GROUP_KM = 0.5
  // Résultats déjà calculés (une entrée par ensemble de flowmaps) : alterner entre choix ne refait pas les calculs
  const crossCaches = new Map()

  const edgeKey = (idx, source, target) => `${idx}|${source}|${target}`

  function crossingEdges(chain = flowChain) {
    const key = `${graphVersion}|${chain.map(e => e.record).join(',')}`
    const known = crossCaches.get(key)
    if (known) return known
    const segs = []
    // Tous les points d'intersection, en tableaux de nombres (un par champ) : il peut y en avoir plusieurs millions,
    // et autant d'objets feraient exploser la mémoire et figeraient la page
    const points = { n: 0, lon: [], lat: [], w: [], ia: [], ib: [], ta: [], tb: [] }
    chain.forEach((entry, idx) => {
      // Mêmes positions que celles dessinées : départ ramené sur la station, décalage qui s'estompe avec le temps
      const nodes = new Map(entry.graph.nodes.map(n => [n.id, n]))
      const start = entry.graph.nodes.find(n => n.role === 'start')
      const dLat = start && entry.anchor ? entry.anchor.lat - start.lat : 0
      const dLon = start && entry.anchor ? entry.anchor.lon - start.lon : 0
      const at = n => {
        const share = Math.max(0, 1 - n.time / FLOW_FADE_DAYS)
        return [n.lon + dLon * share, n.lat + dLat * share]
      }
      for (const e of entry.graph.edges) {
        const a = nodes.get(e.source)
        const b = nodes.get(e.target)
        // Le départ (commun à toutes les flowmaps d'une même station) ne compte pas
        if (a.time < CROSS_SKIP_DAYS) continue
        const [x0, y0] = at(a)
        const [x1, y1] = at(b)
        const cos = Math.cos(((y0 + y1) / 2) * Math.PI / 180)
        segs.push({ idx, rec: entry.record, key: edgeKey(idx, e.source, e.target), x0, y0, x1, y1, cos, km: Math.hypot((x1 - x0) * cos, y1 - y0) * 111.2, w: e.weight ?? 1, t0: a.time, t1: b.time, ht: [], ho: [] })
      }
    })

    // Cases traversées par chaque arête (pour ne comparer que des arêtes voisines)
    const buckets = new Map()
    segs.forEach((sg, i) => {
      const n = Math.max(1, Math.ceil(Math.max(Math.abs(sg.x1 - sg.x0), Math.abs(sg.y1 - sg.y0)) / (CROSS_BUCKET / 2)))
      const seen = new Set()
      for (let k = 0; k <= n; k++) {
        const c = `${Math.floor((sg.x0 + (sg.x1 - sg.x0) * k / n) / CROSS_BUCKET)},${Math.floor((sg.y0 + (sg.y1 - sg.y0) * k / n) / CROSS_BUCKET)}`
        if (seen.has(c)) continue
        seen.add(c)
        if (!buckets.has(c)) buckets.set(c, [])
        buckets.get(c).push(i)
      }
    })
    for (const [c, list] of buckets) {
      for (let i = 0; i < list.length; i++) {
        for (let j = i + 1; j < list.length; j++) {
          const A = segs[list[i]]
          const B = segs[list[j]]
          if (A.idx === B.idx || A.rec === B.rec) continue // jamais une flowmap avec elle-même
          // Intersection de deux segments (x mis à l'échelle de la latitude pour garder les angles)
          const cos = A.cos
          const rx = (A.x1 - A.x0) * cos
          const ry = A.y1 - A.y0
          const sx = (B.x1 - B.x0) * cos
          const sy = B.y1 - B.y0
          const den = rx * sy - ry * sx
          if (den === 0) continue
          const qx = (B.x0 - A.x0) * cos
          const qy = B.y0 - A.y0
          const t = (qx * sy - qy * sx) / den
          const u = (qx * ry - qy * rx) / den
          if (t < 0 || t > 1 || u < 0 || u > 1) continue
          // Le point n'est traité que dans sa propre case (sinon la paire serait comptée plusieurs fois)
          const px = A.x0 + (A.x1 - A.x0) * t
          const py = A.y0 + (A.y1 - A.y0) * t
          if (`${Math.floor(px / CROSS_BUCKET)},${Math.floor(py / CROSS_BUCKET)}` !== c) continue
          // Poids du croisement : produit des poids des deux arêtes (part des trajectoires de chacune), pour que deux
          // branches principales comptent beaucoup plus que deux branches rares
          // ia / ib : flowmaps qui se croisent ; ta / tb : jours avant leur observation au moment du croisement
          points.lon.push(px); points.lat.push(py); points.w.push(A.w * B.w); points.ia.push(A.idx); points.ib.push(B.idx)
          points.ta.push(A.t0 + (A.t1 - A.t0) * t); points.tb.push(B.t0 + (B.t1 - B.t0) * u)
          points.n++
          A.ht.push(t); A.ho.push(B.idx)
          B.ht.push(u); B.ho.push(A.idx)
        }
      }
    }

    // Regroupe les intersections presque au même endroit le long d'une arête
    const profiles = new Map()
    for (const sg of segs) {
      if (sg.ht.length === 0) continue
      // Ordre croissant de t (à égalité, l'ordre d'arrivée : même résultat que l'ancien tri stable des objets)
      const order = sg.ht.map((_, i) => i).sort((a, b) => sg.ht[a] - sg.ht[b] || a - b)
      const gap = sg.km > 0 ? CROSS_GROUP_KM / sg.km : 1
      const groups = []
      let current = null
      for (const i of order) {
        const t = sg.ht[i]
        if (current && t - current.last <= gap) {
          current.last = t
          current.sum += t
          current.count++
          current.others.add(sg.ho[i])
        } else {
          current = { last: t, sum: t, count: 1, others: new Set([sg.ho[i]]) }
          groups.push(current)
        }
      }
      profiles.set(sg.key, groups.map(g => ({ t: g.sum / g.count, n: 1 + g.others.size })))
    }
    const result = { key, profiles, points }
    crossCaches.set(key, result)
    if (crossCaches.size > 8) crossCaches.delete(crossCaches.keys().next().value)
    return result
  }

  // Croisements : les flux restent en gris clair, et on repasse la couleur du chevauchement uniquement sur les
  // tronçons où AU MOINS UN AUTRE flowmap passe au même endroit (nombre de flowmaps différents en couleur).
  // Le point de croisement est repéré le long de l'arête (de 0 à 1) puis reporté sur le tracé du flux avec un pointillé.
  let crossMax = $state(0)

  // Racine : la plupart des croisements sont faibles, on garde de la différence entre 2, 3 et 4 flowmaps
  const overlapColor = (n, max = crossMax) => crossingColor(max > crossMin ? Math.sqrt((n - crossMin) / (max - crossMin)) : 1)

  // Un croisement est un point : on le marque par un tronçon de MARK_PX pixels de chaque côté (sinon il serait
  // invisible quand on est dézoomé). { n -> [[début, fin], …] } en fractions de la longueur du flux.
  const MARK_PX = 6
  function overlapRuns(hits, lengthPx, markPx = MARK_PX) {
    const half = markPx / Math.max(lengthPx, 1)
    const byCount = new Map()
    for (const h of hits) {
      if (h.n < crossMin) continue
      if (!byCount.has(h.n)) byCount.set(h.n, [])
      byCount.get(h.n).push([Math.max(0, h.t - half), Math.min(1, h.t + half)])
    }
    // Pour le pointillé, les tronçons d'un même nombre doivent être triés et ne pas se chevaucher
    for (const [n, runs] of byCount) {
      runs.sort((a, b) => a[0] - b[0])
      const merged = []
      for (const r of runs) {
        const last = merged[merged.length - 1]
        if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1])
        else merged.push([r[0], r[1]])
      }
      byCount.set(n, merged)
    }
    return byCount
  }

  // Longueur approximative d'un flux à l'écran (ligne brisée entre ses 4 points)
  function flowLengthPx(f) {
    let total = 0
    for (let i = 0; i < f.points.length - 1; i++) {
      total += Math.hypot(f.points[i + 1].point[0] - f.points[i].point[0], f.points[i + 1].point[1] - f.points[i].point[1])
    }
    return total
  }

  // Motif de pointillé (pour un tracé dont la longueur est normalisée à 1000) qui ne laisse visibles que les tronçons
  function dashFor(runs) {
    const parts = []
    let at = 0
    for (const [a, b] of runs) {
      parts.push((a - at) * 1000, (b - a) * 1000)
      at = b
    }
    parts.push(2000)
    return parts
  }
  const dashText = parts => parts.map(v => (v === 2000 ? '2000' : v.toFixed(1))).join(' ')

  // Points échantillonnés de la courbe lissée d'un flux, avec leurs longueurs cumulées : un tronçon de croisement est repéré
  // par ses fractions du tracé (de 0 à 1) ; on le retrouve ici pour le dessiner comme un court segment plein
  function curveSamples(f) {
    if (f._s) return f._s
    const xs = [], ys = [], cum = []
    let len = 0
    const add = (x, y) => {
      if (xs.length) len += Math.hypot(x - xs[xs.length - 1], y - ys[ys.length - 1])
      xs.push(x); ys.push(y); cum.push(len)
    }
    const rec = {
      moveTo(x, y) { add(x, y) },
      lineTo(x, y) { add(x, y) },
      closePath() {},
      bezierCurveTo(x1, y1, x2, y2, x, y) {
        const px = xs[xs.length - 1], py = ys[ys.length - 1]
        for (let i = 1; i <= 8; i++) {
          const t = i / 8, u = 1 - t
          add(u * u * u * px + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x,
              u * u * u * py + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y)
        }
      },
    }
    d3.line().curve(d3.curveBasis).context(rec)(f.points.map(p => p.point))
    return (f._s = { xs, ys, cum, total: len })
  }

  // Ajoute au chemin du contexte le tronçon [a, b] (fractions du tracé) de la courbe d'un flux
  function addRun(c, S, a, b) {
    const { xs, ys, cum, total } = S
    if (!(total > 0)) return
    const at = (s, from) => {
      let i = from
      while (i < cum.length - 2 && cum[i + 1] < s) i++
      const seg = cum[i + 1] - cum[i]
      const t = seg > 0 ? Math.min(1, Math.max(0, (s - cum[i]) / seg)) : 0
      return [i, xs[i] + (xs[i + 1] - xs[i]) * t, ys[i] + (ys[i + 1] - ys[i]) * t]
    }
    const [i0, x0, y0] = at(a * total, 0)
    const [i1, x1, y1] = at(b * total, i0)
    c.moveTo(x0, y0)
    for (let j = i0 + 1; j <= i1; j++) c.lineTo(xs[j], ys[j])
    c.lineTo(x1, y1)
  }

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

  // Colore les flux d'une couche : couleur unique, croisements ou temps. `cross` reçoit les tronçons de chevauchement.
  // Renvoie le plus grand nombre de flowmaps qui se chevauchent (pour la légende).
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
    const { profiles } = crossingEdges(chain)
    const pieces = []
    for (const f of flowData) {
      const hits = profiles.get(edgeKey(f.e, f.points[0].parentId, f.points[0].childId))
      if (!hits) continue
      for (const [n, runs] of overlapRuns(hits, flowLengthPx(f))) pieces.push({ f, n, runs })
    }
    const max = d3.max(pieces, p => p.n) || 0
    // niveaux croissants (les plus forts par-dessus), puis par épaisseur : chaque groupe est tracé en un seul trait
    pieces.sort((a, b) => a.n - b.n || widthKey(a.f.weight) - widthKey(b.f.weight))
    crossPieces = pieces.map(p => ({ ...p, color: overlapColor(p.n, max), opacity: 0.95 }))
    paintCross()
    return max
  }

  // Mise en valeur d'un flowmap : on clique sur sa station ; les autres flowmaps s'effacent en gris pâle, le sien garde ses
  // couleurs, et ses zones de croisement avec les autres sont dessinées par-dessus (une teinte par nombre de flowmaps)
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
    // Les épaisseurs restent exactement celles de la flowmap (rien n'est élargi) : les autres flux gardent leurs couleurs,
    // seulement très atténuées, et le flux choisi garde les siennes en pleine opacité
    flowStyle = {
      stroke: f => flowStroke(f, lastFlowMax),
      opacity: f => (mine(f) ? 0.95 : 0.1),
      order: (a, b) => (mine(a) ? 1 : 0) - (mine(b) ? 1 : 0) || a.t - b.t,
    }
    paintFlows()

    // Croisements du flowmap choisi avec tous les autres
    const { profiles } = crossingEdges(flowChain)
    const pieces = []
    for (const f of flowData) {
      if (!mine(f)) continue
      const hits = profiles.get(edgeKey(f.e, f.points[0].parentId, f.points[0].childId))
      if (!hits) continue
      for (const [n, runs] of overlapRuns(hits, flowLengthPx(f), 8)) pieces.push({ f, n, runs })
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

  // Heatmap des croisements : densité des points d'intersection (en pixels écran, recalculée à la fin du zoom),
  // en dégradé quasi continu (beaucoup de niveaux fins, couleurs qui se suivent, sans contour)
  const HEAT_BANDWIDTH = 16
  const HEAT_LEVELS = [0.02, 0.05, 0.09, 0.14, 0.2, 0.27, 0.35, 0.44, 0.54, 0.64, 0.74, 0.84, 0.92]

  // Position projetée (avant zoom) de chaque croisement, calculée une fois : la projection ne change pas
  function projectedPoints(P) {
    if (!P.mx) {
      P.mx = new Array(P.n); P.my = new Array(P.n)
      for (let i = 0; i < P.n; i++) { const [x, y] = projection([P.lon[i], P.lat[i]]); P.mx[i] = x; P.my[i] = y }
    }
    return P
  }

  function drawCrossHeat(current, vb, chain = flowChain, target = heatG) {
    const P = projectedPoints(crossingEdges(chain).points)
    // Coordonnées écran dans des tableaux ; les points bien au-delà du cadre n'influent pas sur la densité (on les saute)
    const X = [], Y = [], W = [], pts = []
    const MARGIN = 200
    const vw = vb.x1 - vb.x0, vh = vb.y1 - vb.y0
    for (let i = 0; i < P.n; i++) {
      // current.apply sans allocation : la projection (fixe) est déjà calculée
      const px = P.mx[i] * current.k + current.x - vb.x0, py = P.my[i] * current.k + current.y - vb.y0
      if (px < -MARGIN || px > vw + MARGIN || py < -MARGIN || py > vh + MARGIN) continue
      pts.push(X.length)
      X.push(px); Y.push(py); W.push(P.w[i])
    }
    if (pts.length === 0) return
    const density = d3.contourDensity()
      .x(i => X[i]).y(i => Y[i]).weight(i => W[i])
      .size([vb.x1 - vb.x0, vb.y1 - vb.y0]).cellSize(2).bandwidth(HEAT_BANDWIDTH)
    const peak = d3.max(density.thresholds(40)(pts), c => c.value) || 1
    const contours = density.thresholds(HEAT_LEVELS.map(f => f * peak))(pts)
    target.selectAll('path')
      .data(contours)
      .join('path')
      .attr('d', d3.geoPath())
      .attr('fill', (c, i) => crossingHeatColor((i + 1) / contours.length))
      .attr('fill-opacity', HEAT_FILL_OPACITY)
  }

  function drawArrivalShapes(current, vb, chain = flowChain, target = arrivalG) {
    const points = []
    for (const entry of chain) {
      for (const n of entry.graph.nodes) {
        if (n.role !== 'end') continue
        const [x, y] = current.apply(projection([n.lon, n.lat]))
        points.push({ x: x - vb.x0, y: y - vb.y0, w: n.trajectories })
      }
    }
    // Une extrémité sans voisine à moins de ISOLATED_DISTANCE pixels n'a rien à regrouper : simple point,
    // sans dégradé. La densité ne concerne que les extrémités qui se regroupent.
    const cells = new Map()
    const cellOf = p => `${Math.floor(p.x / ISOLATED_DISTANCE)},${Math.floor(p.y / ISOLATED_DISTANCE)}`
    for (const p of points) {
      const k = cellOf(p)
      if (!cells.has(k)) cells.set(k, [])
      cells.get(k).push(p)
    }
    const isIsolated = p => {
      const cx = Math.floor(p.x / ISOLATED_DISTANCE)
      const cy = Math.floor(p.y / ISOLATED_DISTANCE)
      for (let i = cx - 1; i <= cx + 1; i++) {
        for (let j = cy - 1; j <= cy + 1; j++) {
          for (const q of cells.get(`${i},${j}`) || []) {
            if (q !== p && Math.hypot(q.x - p.x, q.y - p.y) < ISOLATED_DISTANCE) return false
          }
        }
      }
      return true
    }
    const isolated = points.filter(isIsolated)
    const isolatedSet = new Set(isolated)
    const grouped = points.filter(p => !isolatedSet.has(p))

    // Niveaux espacés en progression (1 %, 3 %, 7 %… du maximum) : quelques points très denses
    // (détroits, bords du modèle) ne doivent pas écraser tout le reste
    const density = d3.contourDensity()
      .x(d => d.x).y(d => d.y).weight(d => d.w)
      .size([vb.x1 - vb.x0, vb.y1 - vb.y0]).cellSize(2).bandwidth(ARRIVAL_BANDWIDTH)
    const peak = d3.max(density.thresholds(40)(grouped), c => c.value) || 1
    // Niveau le plus bas : absolu, la moitié de ce que donne UNE seule trajectoire. Sinon, avec un gros pic
    // quelque part (détroit de Gibraltar…), les extrémités isolées en zone peu dense passent sous le seuil relatif
    // et leurs filaments se terminent sans aucune couleur.
    const single = d3.contourDensity().x(d => d.x).y(d => d.y).weight(d => d.w)
      .size([200, 200]).cellSize(2).bandwidth(ARRIVAL_BANDWIDTH)
    const onePeak = d3.max(single.thresholds(30)([{ x: 100, y: 100, w: 1 }]), c => c.value) || 0
    const floor = 0.5 * onePeak
    const levels = [floor, ...ARRIVAL_LEVELS.map(f => f * peak)].filter((v, i, all) => v > 0 && (i === 0 || v > all[i - 1] * 1.05))
    const contours = grouped.length ? density.thresholds(levels)(grouped) : []
    const top = levels.length
    target.selectAll('path')
      .data(contours)
      .join('path')
      .attr('d', d3.geoPath())
      .attr('fill', (c, i) => arrivalColor((i + 1) / top))
      .attr('fill-opacity', 0.55)
      .attr('stroke', (c, i) => arrivalColor((i + 1) / top))
      .attr('stroke-width', 0.8)
    target.selectAll('circle')
      .data(isolated)
      .join('circle')
      .attr('cx', d => d.x)
      .attr('cy', d => d.y)
      .attr('r', ISOLATED_RADIUS)
      .attr('fill', arrivalColor(ISOLATED_LEVEL))
      .attr('fill-opacity', 0.55)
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
    // Même échelle, même taille, mêmes flowmaps qu'au dernier dessin complet : les flux n'ont pas changé, ils ont
    // seulement été déplacés (moveFlowmap les suit), inutile de tout réécrire
    // Vue Heatmap : les croisements se calculent entre les observations séparées, pas sur le graphe regroupé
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
    const { toNodeDict, computeFlowMap, adjustControlPointDistance } =
      await import('../../../flowmap/flowpat-layout/index.js')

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
    // Premier affichage de beaucoup de flowmaps : on dessine au fur et à mesure du calcul
    const progressive = false // un rendu partiel refaisait tout le dessin à chaque fois (coût quadratique) : on dessine une seule fois
    const finished = []
    // Les flux de chaque flowmap ne dépendent que de la vue (zoom et position) : tant qu'elle ne change pas, on garde
    // le résultat de chaque flowmap et on ne calcule que ceux qu'on n'a pas déjà (alterner entre des choix qui se
    // recoupent, ou ajouter / retirer un flowmap, ne recalcule presque rien)
    const viewKey = `${current.k}|${width}|${height}`
    if (viewKey !== flowCacheView) {
      flowCache.clear()
      flowCacheView = viewKey
    }
    const computeOne = async (entry, index) => {
      let flows = cachedFlows(`${graphVersion}|${entry.record}`, current)
      if (!flows) {
        const nodes = toNodeDict(entry.graph)
        alignStart(nodes, entry.anchor)
        for (const node of Object.values(nodes)) {
          const [x, y] = current.apply(projection([node.lon, node.lat]))
          node.lon = x
          node.lat = y
        }
        flows = await computeFlowMap(nodes, FLOW_WIDTH)
        adjustControlPointDistance(flows, 1)
        // Si la vue a changé pendant le calcul, ce résultat ne correspond plus à elle : on ne le garde pas
        if (flowCacheView !== viewKey) return flows.map(f => ({ ...f, t: entry.offset + f.time, t2: endTime(entry, f), e: index }))
      }
      flowCache.set(`${graphVersion}|${entry.record}`, { flows, x: current.x, y: current.y })
      if (flowCache.size > MAX_CACHED_FLOWMAPS) flowCache.delete(flowCache.keys().next().value)
      // Temps depuis la première observation (décalage du flowmap + son propre temps) : propre au choix affiché,
      // donc posé sur des copies, jamais sur les flux mémorisés
      const copies = flows.map(f => ({ ...f, t: entry.offset + f.time, t2: endTime(entry, f), e: index }))
      finished.push(copies)
      return copies
    }
    // Par petits paquets : si on zoome encore entre-temps, ce calcul devenu inutile s'arrête au paquet suivant
    // (le pool de la bibliothèque ne sait pas annuler les tâches déjà envoyées)
    flowBusy = chain.length > 10
    flowProgress = 0
    // Affichage au fur et à mesure : après chaque paquet, on redessine ce qui est prêt, mais pas plus souvent que
    // toutes les ~0,4 s (et jamais plus de la moitié du temps passé à dessiner : le dessin grossit avec le nombre de flux)
    let lastRenderEnd = performance.now()
    let renderCost = 0
    const all = []
    for (let i = 0; i < chain.length; i += FLOW_BATCH) {
      if (myRequest !== flowRequest) return
      all.push(...await Promise.all(chain.slice(i, i + FLOW_BATCH).map((entry, k) => computeOne(entry, i + k))))
      flowProgress = Math.min(i + FLOW_BATCH, chain.length)
      if (progressive && myRequest === flowRequest && i + FLOW_BATCH < chain.length && performance.now() - lastRenderEnd > Math.max(400, 2 * renderCost)) {
        flowTransform = current
        const t = performance.now()
        await renderFlows(finished.flat(), maxTime, false)
        if (myRequest !== flowRequest) return
        lastRenderEnd = performance.now()
        renderCost = lastRenderEnd - t
      }
    }
    if (myRequest !== flowRequest) return
    flowBusy = false
    flowTransform = current
    const drawn = await renderFlows(all.flat(), maxTime)
    if (!drawn || myRequest !== flowRequest) return
    if (!mergeFailed) lastRenderSig = sig
  }

  // ---- Comparaison : flowmaps de chaque côté de la barre ----
  // Chaque côté affiche un des choix enregistrés. Les flux sont calculés avec la même mémoire que l'affichage normal
  // (un flowmap déjà calculé pour cette vue n'est pas recalculé), puis dessinés dans une couche propre au côté,
  // découpée par la barre.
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
    // Clair : les couleurs se multiplient (le chevauchement devient plus sombre). Sombre : le mélange n'a pas de fond
    // clair à assombrir, on garde la transparence seule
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
    const { toNodeDict, computeFlowMap, adjustControlPointDistance } =
      await import('../../../flowmap/flowpat-layout/index.js')
    const current = transform
    const viewKey = `${current.k}|${width}|${height}`
    if (viewKey !== flowCacheView) {
      flowCache.clear()
      flowCacheView = viewKey
    }
    const entryFlows = async (entry, index) => {
      let flows = cachedFlows(`${graphVersion}|${entry.record}`, current)
      if (!flows) {
        const nodes = toNodeDict(entry.graph)
        alignStart(nodes, entry.anchor)
        for (const node of Object.values(nodes)) {
          const [x, y] = current.apply(projection([node.lon, node.lat]))
          node.lon = x
          node.lat = y
        }
        flows = await computeFlowMap(nodes, FLOW_WIDTH)
        adjustControlPointDistance(flows, 1)
        if (flowCacheView !== viewKey) return flows.map(f => ({ ...f, t: entry.offset + f.time, e: index }))
      }
      flowCache.set(`${graphVersion}|${entry.record}`, { flows, x: current.x, y: current.y })
      if (flowCache.size > MAX_CACHED_FLOWMAPS) flowCache.delete(flowCache.keys().next().value)
      return flows.map(f => ({ ...f, t: entry.offset + f.time, e: index }))
    }
    // On ne calcule que les flowmaps qui peuvent apparaître : ceux qui sortent largement de l'écran sont ignorés.
    // Une marge d'un écran évite que le déplacement de la carte montre des trous avant le recalcul.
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

    // Les deux côtés se calculent EN ALTERNANCE (un paquet de A, un paquet de B…), puis se dessinent ensemble :
    // le même moteur de calcul sert aux deux, donc l'un ne passe plus devant l'autre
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

  // Les flux sont dessinés sur un CANVAS (et non en dizaines de milliers d'éléments SVG) : plus léger en mémoire, et bien plus
  // rapide dans Safari. `flowData` garde les flux calculés (aux coordonnées de la vue `flowTransform`) ; on les redessine
  // à n'importe quelle vue (déplacement : simple décalage, zoom : mise à l'échelle en attendant le recalcul).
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

  // Épaisseurs regroupées par quart d'octave (erreur < 9 %) : les épaisseurs vont de 0,01 à plus de 10
  const widthKey = w => Math.round(Math.log2(Math.max(w, 1e-6)) * 4)
  const widthOf = key => Math.pow(2, key / 4)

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
    // Les tronçons de même niveau et de même épaisseur forment UN chemin (un seul trait) : des centaines de milliers de
    // traits séparés seraient très lents. Les niveaux les plus forts sont dessinés en dernier (par-dessus).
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

  // Dessine (ou redessine) les flux à la vue courante, par tranches de ~12 ms pour ne pas figer la page. Rend false si un
  // dessin plus récent a pris le relais.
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

  // Flowmap fusionné : le serveur lance le pipeline (long la première fois) ; on interroge son avancement jusqu'au résultat
  // Temps d'arrivée d'un flux (nœud d'arrivée) : seulement pour le flowmap fusionné, dont les flux sont dessinés en dégradé
  const endTime = (entry, f) => entry.times ? entry.offset + (entry.times.get(String(f.points[0].childId)) ?? f.time) : undefined
  const MERGED_THICKEST = 2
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
        await new Promise(r => setTimeout(r, 2000))
      }
      raw = await (await fetch(`${API}/flowmap-merge/${key}/graph`)).json()
      mergedMemo.set(key, raw)
      if (mergedMemo.size > 3) mergedMemo.delete(mergedMemo.keys().next().value)
    }
    return scaleMerged(raw, key, chain)
  }

  // Les poids du graphe fusionné sont des parts de TOUTES les trajectoires (très petites quand la sélection est grosse) :
  // on les ramène pour que le flux le plus épais ait la largeur de MERGED_THICKEST flowmaps seuls.
  // Rattachement aux stations (comme alignStart pour un flowmap seul) : chaque départ du graphe fusionné est ramené sur
  // la station des observations qui en partent (moyenne de leurs décalages), et ce décalage est transmis aux nœuds
  // suivants (moyenne des parents, pondérée par les trajectoires) en s'estompant avec le temps (nul après FLOW_FADE_DAYS).
  function alignMerged(raw, chain) {
    const starts = chain
      .map(e => ({ s: e.graph.nodes.find(n => n.role === 'start'), a: e.anchor }))
      .filter(x => x.s && x.a)
    const offset = new Map() // id du nœud -> [dLat, dLon]
    for (const n of raw.nodes) {
      if (n.role !== 'start') continue
      let near = starts.filter(x => Math.abs(x.s.lat - n.lat) < 1e-4 && Math.abs(x.s.lon - n.lon) < 1e-4)
      if (near.length === 0) near = starts.filter(x => Math.abs(x.s.lat - n.lat) < 0.2 && Math.abs(x.s.lon - n.lon) < 0.2)
      if (near.length === 0) { offset.set(n.id, [0, 0]); continue }
      offset.set(n.id, [d3.mean(near, x => x.a.lat - x.s.lat), d3.mean(near, x => x.a.lon - x.s.lon)])
    }
    const parents = new Map()
    for (const e of raw.edges) {
      if (!parents.has(e.target)) parents.set(e.target, [])
      parents.get(e.target).push(e)
    }
    for (const n of [...raw.nodes].sort((a, b) => a.time - b.time)) {
      if (offset.has(n.id)) continue
      let total = 0, dLat = 0, dLon = 0
      for (const e of parents.get(n.id) ?? []) {
        const o = offset.get(e.source)
        if (!o) continue
        total += e.trajectories
        dLat += o[0] * e.trajectories
        dLon += o[1] * e.trajectories
      }
      offset.set(n.id, total > 0 ? [dLat / total, dLon / total] : [0, 0])
    }
    return n => {
      const [dLat, dLon] = offset.get(n.id) ?? [0, 0]
      const share = Math.max(0, 1 - n.time / FLOW_FADE_DAYS)
      return { lat: n.lat + dLat * share, lon: n.lon + dLon * share }
    }
  }

  function scaleMerged(raw, key, chain) {
    const place = alignMerged(raw, chain)
    const top = Math.max(1, ...raw.edges.map(e => e.trajectories))
    const scale = MERGED_THICKEST / top
    const inSum = new Map()
    const outSum = new Map()
    for (const e of raw.edges) {
      inSum.set(e.target, (inSum.get(e.target) ?? 0) + e.trajectories)
      outSum.set(e.source, (outSum.get(e.source) ?? 0) + e.trajectories)
    }
    const nodes = raw.nodes.map(n => ({ ...n, ...place(n), weight: Math.max(inSum.get(n.id) ?? 0, outSum.get(n.id) ?? 0) * scale }))
    return {
      record: `merged-${key}`, anchor: null, offset: 0, times: new Map(nodes.map(n => [String(n.id), n.time])),
      graph: { ...raw, nodes, edges: raw.edges.map(e => ({ ...e, weight: e.trajectories * scale })) }
    }
  }

  function alignStart(nodes, anchor) {
    const start = Object.values(nodes).find(n => n.role === 'start')
    if (!start || !anchor) return
    const dLat = anchor.lat - start.lat
    const dLon = anchor.lon - start.lon
    for (const node of Object.values(nodes)) {
      const share = Math.max(0, 1 - node.time / FLOW_FADE_DAYS)
      node.lat += dLat * share
      node.lon += dLon * share
    }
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
    // Toutes les stations à flowmap de la période, d'après leur position réelle : les points affichés sont parfois
    // regroupés quand on est dézoomé, ce qui ferait oublier des stations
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
  const CROSS_CELL_PX = 6
  const DAY = 86400000

  const toScreen = p => {
    const [px, py] = projection([p.lon, p.lat])
    return [transform.x + px * transform.k, transform.y + py * transform.k]
  }

  // Centre (en pixels écran) de la zone la plus dense en croisements, pondérés ; `near` limite la recherche autour d'un clic
  function crossPeak(points, near) {
    const key = (cx, cy) => (cx + 200000) * 400000 + (cy + 200000)
    const cells = new Map()
    projectedPoints(points)
    for (let i = 0; i < points.n; i++) {
      const x = transform.x + points.mx[i] * transform.k, y = transform.y + points.my[i] * transform.k
      if (near && Math.hypot(x - near.x, y - near.y) > near.r + CROSS_CELL_PX * 2) continue
      const k = key(Math.floor(x / CROSS_CELL_PX), Math.floor(y / CROSS_CELL_PX))
      cells.set(k, (cells.get(k) ?? 0) + points.w[i])
    }
    let best = null
    let bestSum = 0
    for (const k of cells.keys()) {
      const cx = Math.floor(k / 400000) - 200000
      const cy = (k % 400000) - 200000
      const x = (cx + 0.5) * CROSS_CELL_PX
      const y = (cy + 0.5) * CROSS_CELL_PX
      if (near && Math.hypot(x - near.x, y - near.y) > near.r) continue
      let sum = 0
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) sum += cells.get(key(cx + dx, cy + dy)) ?? 0
      if (sum > bestSum) { bestSum = sum; best = { x, y } }
    }
    return best
  }

  const shiftDate = (date, days) => {
    const t = Date.parse(date)
    return Number.isNaN(t) ? null : t - Math.round(days) * DAY
  }
  const isoDay = ms => new Date(ms).toISOString().slice(0, 10)

  // Sélectionne la zone autour de (sx, sy) : `snap` aimante le clic sur le plus fort croisement proche, sinon on prend
  // le maximum de toute la carte. Résultat dans `crossZone` : centre, rayon, nombre de croisements, dates, flowmaps.
  function selectCrossZone(sx, sy, snap) {
    const chain = flowChain
    const points = crossingEdges(chain).points
    const peak = crossPeak(points, snap ? { x: sx, y: sy, r: CROSS_ZONE_PX * 1.5 } : null)
    if (!peak) {
      crossZone = null
      flowNotice = snap ? 'No crossing near this point' : 'No crossing to select'
      return
    }
    flowNotice = ''
    // Rayon de la zone en km (la zone est géographique : elle reste la même quand on zoome)
    const [lon0, lat0] = projection.invert(transform.invert([peak.x, peak.y]))
    const [lon1, lat1] = projection.invert(transform.invert([peak.x + CROSS_ZONE_PX, peak.y]))
    const kmBetween = (aLon, aLat, bLon, bLat) => Math.hypot((bLon - aLon) * Math.cos(((aLat + bLat) / 2) * Math.PI / 180), bLat - aLat) * 111.2
    const radiusKm = kmBetween(lon0, lat0, lon1, lat1)
    // Indices des croisements à moins de radiusKm du point
    const inside = (lon, lat) => {
      const out = []
      for (let i = 0; i < points.n; i++) if (kmBetween(lon, lat, points.lon[i], points.lat[i]) <= radiusKm) out.push(i)
      return out
    }
    let members = inside(lon0, lat0)
    // Centre : moyenne des croisements de la zone, pondérée
    let sw = 0, sLon = 0, sLat = 0
    for (const i of members) { const w = points.w[i]; sw += w; sLon += w * points.lon[i]; sLat += w * points.lat[i] }
    const lon = sw > 0 ? sLon / sw : lon0
    const lat = sw > 0 ? sLat / sw : lat0
    members = inside(lon, lat)

    // Par flowmap : date moyenne à laquelle son flux passe là (date de l'observation moins les jours de trajet)
    const per = new Map()
    let weight = 0, dMin = Infinity, dMax = -Infinity, dSum = 0, dW = 0
    const add = (idx, days, w) => {
      const e = chain[idx]
      const ms = e ? shiftDate(e.date, days) : null
      let it = per.get(idx)
      if (!it) { it = { n: 0, days: 0, ms: 0, w: 0, dated: 0 }; per.set(idx, it) }
      it.n++; it.days += days * w; it.w += w
      if (ms !== null) { it.ms += ms * w; it.dated += w; dMin = Math.min(dMin, ms); dMax = Math.max(dMax, ms); dSum += ms * w; dW += w }
    }
    for (const i of members) {
      const w = points.w[i]
      weight += w
      add(points.ia[i], points.ta[i], w)
      add(points.ib[i], points.tb[i], w)
    }
    const items = [...per.entries()].map(([idx, it]) => ({
      record: chain[idx].record,
      species: chain[idx].species,
      observation_date: chain[idx].date ?? null,
      crossing_date: it.dated > 0 ? isoDay(it.ms / it.dated) : null,
      days_before_observation: +(it.days / it.w).toFixed(1),
      crossings: it.n,
    })).sort((a, b) => b.crossings - a.crossings)
    crossZone = {
      lon: +lon.toFixed(5), lat: +lat.toFixed(5), radius_km: +radiusKm.toFixed(1),
      crossings: members.length, weight: +weight.toFixed(3), flowmaps: items.length,
      date_mean: dW > 0 ? isoDay(dSum / dW) : null,
      date_min: dMin < Infinity ? isoDay(dMin) : null,
      date_max: dMax > -Infinity ? isoDay(dMax) : null,
      items, chainKey: chainKey(),
    }
    // Zone hors de l'écran : on y amène la carte
    const [zx, zy] = toScreen({ lon, lat })
    if (zx < 0 || zy < 0 || zx > width || zy > height) {
      const [px, py] = projection([lon, lat])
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

  // Fond de carte (terres, côtes, frontières) dessiné sur un canvas sous le SVG : bien plus rapide
  // à redessiner pendant le zoom que de gros tracés SVG.
  let bgEl = $state()
  let bgCtx
  let landBase2D = null
  let landDetail2D = null
  let borders2D = null
  let bgDrawing = false

  let scale = 1
  let offX = 0
  let offY = 0

  // Zone réellement visible du canvas, dans le repère de la carte (déborde de [0, width] x [0, height]
  // quand le cadre n'a pas les mêmes proportions qu'au chargement)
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
    // La densité de pixels peut changer après le chargement (zoom du navigateur, autre écran) :
    // on la relit à chaque redimensionnement pour que les canvas restent nets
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

  // Pendant un zoom ou un déplacement, les deux canvas (fond de carte, stations) ne sont pas redessinés à chaque mouvement de
  // souris (coûteux, surtout dans Safari) : on les déplace en CSS depuis la vue où ils ont été dessinés, et on les redessine
  // nettement toutes les ~100 ms et à la fin du geste.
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

  // Fin d'un geste : en plus, les flux sont redessinés nets à la nouvelle position. Un simple déplacement ne demande aucun
  // recalcul (même échelle) ; un zoom change l'échelle : les flux sont alors recalculés et redessinés par drawFlowmap.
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

  // La carte 10m contient 3 polygones parasites (4 points chacun) qui couvrent tout le globe :
  // d3 remplirait alors toute la mer. On les retire (aire de plus d'un hémisphère).
  // Côte détaillée (GSHHG, Méditerranée) : chargée seulement quand on zoome assez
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
      ctx.setTransform(ratio * scale, 0, 0, ratio * scale, ratio * offX, ratio * offY)
      ctx.lineWidth = STROKE / scale
      ctx.strokeStyle = POINT_STROKE

      const vb = visibleBox()
      const r = getPointRadius()
      const menuStations = new Set(flowMenu ? flowMenu.items.map(i => i.id) : [])
      // Superposition : on ne dessine que les stations de départ et les voisins de chacun des deux choix (pas les autres stations)
      const sides = compare
        ? [{ list: [], x0: vb.x0 - r, x1: vb.x1 + r, chain: sideChains.A, cands: sideCandidates.A, color: overlayColors === 'duo' ? duoColor('A') : sideColor('A') }, { list: [], x0: vb.x0 - r, x1: vb.x1 + r, chain: sideChains.B, cands: sideCandidates.B, color: overlayColors === 'duo' ? duoColor('B') : sideColor('B') }]
        : [{ list: drawn, x0: null, x1: null, chain: [] }]
      for (const side of sides) {
      ctx.save()
      if (side.x0 !== null) {
        ctx.beginPath()
        ctx.rect(side.x0, vb.y0 - r, side.x1 - side.x0, vb.y1 - vb.y0 + 2 * r)
        ctx.clip()
      }
      for (const p of side.list) {
        const sx = transform.x + p.x * transform.k
        const sy = transform.y + p.y * transform.k
        if (sx < vb.x0 - r || sx > vb.x1 + r || sy < vb.y0 - r || sy > vb.y1 + r) continue
        // Quand un flowmap est affiché, on ne garde que ses stations, les voisins (candidats) et celles du menu ouvert
        // (dont celle qu'on survole) : les autres ne sont pas dessinées du tout
        if (hideObs && !chainStations.has(p.d.id) && !menuStations.has(p.d.id) && !(editing && flowByStation.has(p.d.id))) continue
        if (flowChain.length > 0 && !candidates.has(p.d.id) && !chainStations.has(p.d.id) && !menuStations.has(p.d.id) && !(editing && flowByStation.has(p.d.id))) continue
        ctx.globalAlpha = p.faded ? 0.2 : 1
        ctx.fillStyle = p.color
        ctx.beginPath()
        ctx.arc(sx, sy, r, 0, 2 * Math.PI)
        ctx.fill()
        ctx.stroke()
      }
      // Comparaison : voisins du côté (orange, comme pour une sélection seule)
      for (const c of side.cands ?? []) {
        const [px, py] = projection([c.lon, c.lat])
        const sx = transform.x + px * transform.k
        const sy = transform.y + py * transform.k
        if (sx < vb.x0 - 2 * r || sx > vb.x1 + 2 * r || sy < vb.y0 - 2 * r || sy > vb.y1 + 2 * r) continue
        ctx.globalAlpha = 1
        ctx.fillStyle = candidateColor(c.weight)
        ctx.lineWidth = 1.5 / scale
        ctx.strokeStyle = side.color ?? '#222'
        ctx.beginPath()
        ctx.arc(sx, sy, r * 1.3, 0, 2 * Math.PI)
        ctx.fill()
        ctx.stroke()
      }
      ctx.lineWidth = STROKE / scale
      ctx.strokeStyle = POINT_STROKE
      // Comparaison : station de départ de chaque flowmap du côté (point gris avec anneau)
      const seenStart = new Set()
      for (const e of side.chain) {
        if (seenStart.has(e.id)) continue
        seenStart.add(e.id)
        const [px, py] = projection([e.anchor.lon, e.anchor.lat])
        const sx = transform.x + px * transform.k
        const sy = transform.y + py * transform.k
        if (sx < vb.x0 - r || sx > vb.x1 + r || sy < vb.y0 - r || sy > vb.y1 + r) continue
        ctx.globalAlpha = 1
        ctx.fillStyle = FADED_POINT
        ctx.lineWidth = STROKE / scale
        ctx.strokeStyle = POINT_STROKE
        ctx.beginPath()
        ctx.arc(sx, sy, r, 0, 2 * Math.PI)
        ctx.fill()
        ctx.stroke()
        ctx.lineWidth = 2 / scale
        ctx.strokeStyle = side.color ?? REF_STROKE
        ctx.beginPath()
        ctx.arc(sx, sy, r * 1.8, 0, 2 * Math.PI)
        ctx.stroke()
      }
      ctx.restore()
      }
      ctx.globalAlpha = 1

      if (showFlowmaps && !neighborMode && !compare) {
        for (const p of drawn) {
          if (!flowByStation.has(p.d.id) && !chainStations.has(p.d.id)) continue
          if (hideObs && !chainStations.has(p.d.id) && !(editing && flowByStation.has(p.d.id))) continue
          const sx = transform.x + p.x * transform.k
          const sy = transform.y + p.y * transform.k
          if (sx < vb.x0 - r || sx > vb.x1 + r || sy < vb.y0 - r || sy > vb.y1 + r) continue
          // Anneau sur les stations à flowmap, seulement tant qu'aucun flowmap n'est affiché
          if (flowRecord === null || (editing && !chainStations.has(p.d.id))) {
            ctx.beginPath()
            ctx.arc(sx, sy, r, 0, 2 * Math.PI)
            ctx.lineWidth = 4.5 / scale
            ctx.strokeStyle = FLOW_AVAILABLE_HALO
            ctx.stroke()
            ctx.lineWidth = 2.2 / scale
            ctx.strokeStyle = FLOW_AVAILABLE
            ctx.stroke()
          }
          // Station du flowmap affiché (cercle noir) ou de la ligne survolée dans le menu (cercle rouge)
          if (chainStations.has(p.d.id) || p.d.id === hoveredStation) {
            ctx.lineWidth = 2 / scale
            ctx.beginPath()
            ctx.arc(sx, sy, r * 1.8, 0, 2 * Math.PI)
            ctx.strokeStyle = p.d.id === hoveredStation ? FLOWMAP_STROKE : REF_STROKE
            ctx.stroke()
          }
          // Station du flowmap mis en valeur : double anneau de la couleur d'accent
          if (highlightMode && focusRecord && flowChain.some(e => e.record === focusRecord && e.id === p.d.id)) {
            ctx.lineWidth = 3 / scale
            ctx.beginPath()
            ctx.arc(sx, sy, r * 2.5, 0, 2 * Math.PI)
            ctx.strokeStyle = '#4338ca'
            ctx.stroke()
          }
        }
        // Stations de départ absentes des points chargés (autre période, autre zone ou autre niveau de regroupement
        // que ceux de l'affichage courant, par exemple quand on alterne entre des choix) : on les dessine d'après
        // leur position, pour qu'un départ de flowmap reste toujours visible
        if (flowChain.length > 0) {
          const present = new Set(drawn.map(p => p.d.id))
          const done = new Set()
          for (const e of flowChain) {
            if (present.has(e.id) || done.has(e.id)) continue
            done.add(e.id)
            const [px, py] = projection([e.anchor.lon, e.anchor.lat])
            const sx = transform.x + px * transform.k
            const sy = transform.y + py * transform.k
            if (sx < vb.x0 - r || sx > vb.x1 + r || sy < vb.y0 - r || sy > vb.y1 + r) continue
            ctx.fillStyle = FADED_POINT
            ctx.lineWidth = STROKE / scale
            ctx.strokeStyle = POINT_STROKE
            ctx.beginPath()
            ctx.arc(sx, sy, r, 0, 2 * Math.PI)
            ctx.fill()
            ctx.stroke()
            ctx.lineWidth = 2 / scale
            ctx.strokeStyle = REF_STROKE
            ctx.beginPath()
            ctx.arc(sx, sy, r * 1.8, 0, 2 * Math.PI)
            ctx.stroke()
          }
        }
        ctx.lineWidth = STROKE / scale
        ctx.strokeStyle = POINT_STROKE
      }

      if (candidates.size > 0) {
        // Stations candidates : le point prend la couleur du poids du flux (une seule information), un peu plus gros
        // (d'après leur position : leurs observations peuvent être hors de la période de la heatmap, donc absentes
        // des points chargés)
        for (const [, found] of candidates) {
          if (found.lat == null) continue
          const [px, py] = projection([found.lon, found.lat])
          const sx = transform.x + px * transform.k
          const sy = transform.y + py * transform.k
          if (sx < vb.x0 - 2 * r || sx > vb.x1 + 2 * r || sy < vb.y0 - 2 * r || sy > vb.y1 + 2 * r) continue
          ctx.fillStyle = candidateColor(found.weight)
          ctx.lineWidth = 1.5 / scale
          ctx.strokeStyle = '#222'
          ctx.beginPath()
          ctx.arc(sx, sy, r * 1.3, 0, 2 * Math.PI)
          ctx.fill()
          ctx.stroke()
        }
        ctx.lineWidth = STROKE / scale
        ctx.strokeStyle = POINT_STROKE
      }

      if (crossZone && showCrossHeat && crossZone.chainKey === chainKeyNow) {
        const [sx, sy] = toScreen(crossZone)
        const [ex] = toScreen({ lon: crossZone.lon + crossZone.radius_km / (111.2 * Math.cos(crossZone.lat * Math.PI / 180)), lat: crossZone.lat })
        ctx.strokeStyle = '#ffffff'
        ctx.lineWidth = 5 / scale
        ctx.beginPath()
        ctx.arc(sx, sy, Math.max(Math.abs(ex - sx), 8), 0, 2 * Math.PI)
        ctx.stroke()
        ctx.strokeStyle = '#d6249f'
        ctx.lineWidth = 2.5 / scale
        ctx.beginPath()
        ctx.arc(sx, sy, Math.max(Math.abs(ex - sx), 8), 0, 2 * Math.PI)
        ctx.stroke()
        ctx.fillStyle = '#d6249f'
        ctx.beginPath()
        ctx.arc(sx, sy, 3, 0, 2 * Math.PI)
        ctx.fill()
      }

      const refPoint = drawn.find(p => p.isRef)
      if (refPoint) {
        ctx.lineWidth = 2 / scale
        ctx.strokeStyle = REF_STROKE
        ctx.beginPath()
        ctx.arc(transform.x + refPoint.x * transform.k, transform.y + refPoint.y * transform.k, r * 1.8, 0, 2 * Math.PI)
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

    // Points chargés sur une zone plus large que l'écran (la moitié en plus de chaque côté), pour qu'il n'y ait
    // pas de bord vide quand on déplace la carte avant la fin du chargement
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

  // Les calculs d'analyse sont lourds : on laisse d'abord la case se redessiner (avec l'indicateur de chargement),
  // puis on calcule, pour que le clic réponde tout de suite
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

  // La liste des flowmaps dépend des filtres (période, espèce) : on la recharge quand ils changent
  // Curseurs de correspondance ou filtre d'espèce modifiés : on recalcule les stations candidates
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
  <svg bind:this={analysisSvgEl} class="analysis-svg" style={clipLeft !== null ? `clip-path: inset(0 0 0 ${clipLeft}%)` : ''}></svg>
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