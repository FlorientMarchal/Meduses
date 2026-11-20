// Export de la carte affichée : SVG (vectoriel) et PNG (le même SVG rasterisé).
// Le SVG est assemblé couche par couche, dans l'ordre de l'écran : mer, terres, calque SVG (flux, analyses),
// points (rejoués dans un faux contexte canvas qui écrit des cercles), légende (relue dans le DOM).

// Les caractères de contrôle sont interdits en XML : un seul rend tout le SVG illisible
const esc = s => String(s ?? '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
const num = n => Math.round(n * 100) / 100

// Faux CanvasRenderingContext2D : ne gère que ce que dessine `paintPoints` (cercles pleins ou en anneau)
export class SvgContext {
  constructor() {
    this.out = []
    this.fillStyle = '#000'
    this.strokeStyle = '#000'
    this.lineWidth = 1
    this.globalAlpha = 1
    this.m = [1, 0, 0, 1, 0, 0]
    this.stack = []
    this.arcs = []
  }
  setTransform(a, b, c, d, e, f) { this.m = [a, b, c, d, e, f] }
  save() { this.stack.push({ m: [...this.m], fillStyle: this.fillStyle, strokeStyle: this.strokeStyle, lineWidth: this.lineWidth, globalAlpha: this.globalAlpha }) }
  restore() { Object.assign(this, this.stack.pop() ?? {}) }
  clearRect() {}
  setLineDash() {}
  rect() {}
  clip() {}
  beginPath() { this.arcs = [] }
  arc(x, y, r) { this.arcs.push([x, y, r]) }
  circles(fill) {
    const [a, , , d, e, f] = this.m
    for (const [x, y, r] of this.arcs) {
      const base = `cx="${num(a * x + e)}" cy="${num(d * y + f)}" r="${num(a * r)}"`
      const op = this.globalAlpha < 1 ? ` opacity="${this.globalAlpha}"` : ''
      this.out.push(fill
        ? `<circle ${base} fill="${esc(this.fillStyle)}"${op}/>`
        : `<circle ${base} fill="none" stroke="${esc(this.strokeStyle)}" stroke-width="${num(this.lineWidth * a)}"${op}/>`)
    }
  }
  fill() { this.circles(true) }
  stroke() { this.circles(false) }
}

// Dégradé CSS « linear-gradient(to right, c1 p1, c2 p2…) » -> arrêts SVG
function gradientStops(css) {
  const m = /linear-gradient\((.*)\)/.exec(css)
  if (!m) return null
  const parts = []
  let depth = 0, cur = ''
  for (const ch of m[1]) {
    if (ch === '(') depth++
    if (ch === ')') depth--
    if (ch === ',' && depth === 0) { parts.push(cur.trim()); cur = '' } else cur += ch
  }
  parts.push(cur.trim())
  if (/^(to |[\d.]+deg)/.test(parts[0])) parts.shift()
  return parts.map((p, i) => {
    const mm = /^(.*?)\s+([\d.]+)%$/.exec(p)
    return { color: mm ? mm[1] : p, at: mm ? +mm[2] : (parts.length > 1 ? 100 * i / (parts.length - 1) : 0) }
  })
}

// La légende est relue telle qu'elle est affichée : fond, textes, dégradés et pastilles, à leur position exacte
function legendToSvg(root, origin, defs, prefix) {
  const legends = root.querySelector('.legends')
  if (!legends) return ''
  const out = []
  const rel = r => ({ x: r.left - origin.left, y: r.top - origin.top, w: r.width, h: r.height })
  const box = rel(legends.getBoundingClientRect())
  const cs = getComputedStyle(legends)
  out.push(`<rect x="${num(box.x)}" y="${num(box.y)}" width="${num(box.w)}" height="${num(box.h)}" fill="${esc(cs.backgroundColor)}"/>`)
  let gid = 0
  const walk = el => {
    for (const node of el.childNodes) {
      if (node.nodeType === 3) {
        const text = node.textContent.replace(/\s+/g, ' ').trim()
        if (!text) continue
        const range = document.createRange()
        range.selectNodeContents(node)
        const r = rel(range.getBoundingClientRect())
        const st = getComputedStyle(node.parentElement)
        const anchor = st.textAlign === 'right' ? 'end' : 'start'
        const x = anchor === 'end' ? r.x + r.w : r.x
        out.push(`<text x="${num(x)}" y="${num(r.y + r.h / 2)}" dominant-baseline="central" text-anchor="${anchor}" font-family="${esc(st.fontFamily)}" font-size="${st.fontSize}" font-weight="${st.fontWeight}" fill="${esc(st.color)}">${esc(text)}</text>`)
      } else if (node.nodeType === 1) {
        const st = getComputedStyle(node)
        const r = rel(node.getBoundingClientRect())
        if (node.classList.contains('bar')) {
          const stops = gradientStops(st.backgroundImage)
          const id = `${prefix}lg${++gid}`
          if (stops) {
            defs.push(`<linearGradient id="${id}" x1="0" x2="1" y1="0" y2="0">${stops.map(s => `<stop offset="${s.at}%" stop-color="${esc(s.color)}"/>`).join('')}</linearGradient>`)
          }
          out.push(`<rect x="${num(r.x)}" y="${num(r.y)}" width="${num(r.w)}" height="${num(r.h)}" fill="${stops ? `url(#${id})` : esc(st.backgroundColor)}"/>`)
        } else if (node.tagName === 'I') {
          const round = parseFloat(st.borderRadius) > 0 || st.borderRadius.includes('%')
          const stroke = parseFloat(st.borderTopWidth) > 0 ? ` stroke="${esc(st.borderTopColor)}" stroke-width="${st.borderTopWidth}"` : ''
          out.push(round
            ? `<ellipse cx="${num(r.x + r.w / 2)}" cy="${num(r.y + r.h / 2)}" rx="${num(r.w / 2)}" ry="${num(r.h / 2)}" fill="${esc(st.backgroundColor)}"${stroke}/>`
            : `<rect x="${num(r.x)}" y="${num(r.y)}" width="${num(r.w)}" height="${num(r.h)}" fill="${esc(st.backgroundColor)}"${stroke}/>`)
        } else walk(node)
      }
    }
  }
  walk(legends)
  return out.join('')
}

// Les flux comptent des dizaines de milliers de tracés : 1 décimale (un dixième de pixel) divise le poids du fichier par deux
const shorten = svg => svg.replace(/ d="([^"]*)"/g, (_, d) => ` d="${d.replace(/(\d+\.\d)\d+/g, '$1').replace(/\.0(?!\d)/g, '')}"`)

// parts : { svgEl, wrapperEl, width, height, sea, matrix, land, borders, mapStyle, points, transparent, clipLeft, prefix }
// Rend { defs, map, legend } : la carte (mer, terres, flux, stations) et sa légende, séparées pour pouvoir les assembler
// Les identifiants de la carte clonée (découpages) reçoivent le préfixe de leur carte : deux cartes exportées ensemble
// ne doivent pas partager d'identifiants
function prefixIds(xml, prefix) {
  if (!prefix) return xml
  return xml.replace(/ id="([^"]+)"/g, ` id="${prefix}$1"`).replace(/url\(#([^)]+)\)/g, `url(#${prefix}$1)`)
}

export function buildParts(parts) {
  const { width: W, height: H } = parts
  const prefix = parts.prefix ?? ''
  const [k, tx, ty] = parts.matrix
  const clone = parts.svgEl.cloneNode(true)
  clone.removeAttribute('style')
  clone.removeAttribute('class')
  clone.setAttribute('x', 0)
  clone.setAttribute('y', 0)
  clone.setAttribute('width', num(W))
  clone.setAttribute('height', num(H))
  // Les flux et croisements sont dans un second SVG (superposé) : on les recopie dans le même dessin, dans le même ordre
  // Ordre de l'écran : flux (dessinés sur canvas à l'écran, régénérés en SVG), heatmap des croisements, puis croisements
  const FLOWS = '__flows__'
  if (parts.flowPaths) { const mark = document.createElementNS('http://www.w3.org/2000/svg', 'g'); mark.setAttribute('id', FLOWS); clone.appendChild(mark) }
  if (parts.analysisSvgEl) for (const node of parts.analysisSvgEl.childNodes) clone.appendChild(node.cloneNode(true))
  // Tronçons de croisement (dessinés sur canvas à l'écran), au-dessus de tout le reste
  if (parts.crossPaths) { const mark = document.createElementNS('http://www.w3.org/2000/svg', 'g'); mark.setAttribute('id', '__cross__'); clone.appendChild(mark) }
  const defs = []
  const origin = parts.wrapperEl.getBoundingClientRect()
  const legend = legendToSvg(parts.wrapperEl, origin, defs, prefix)
  const m = parts.mapStyle
  let map = (parts.transparent ? '' : `<rect width="${num(W)}" height="${num(H)}" fill="${esc(parts.sea)}"/>`
    + `<g transform="matrix(${k} 0 0 ${k} ${num(tx)} ${num(ty)})">`
    + `<path d="${parts.land}" fill="${esc(m.land)}" stroke="${esc(m.landStroke)}" stroke-width="${1 / k}"/>`
    + `<path d="${parts.borders}" fill="none" stroke="${esc(m.border)}" stroke-width="${0.5 / k}" stroke-dasharray="${3 / k} ${2 / k}"/>`
    + `</g>`)
    + shorten(prefixIds(new XMLSerializer().serializeToString(clone).replace(/ xmlns="[^"]*"/, '').replace(/<g id="__flows__"\s*\/>|<g id="__flows__"><\/g>/, () => parts.flowPaths || '').replace(/<g id="__cross__"\s*\/>|<g id="__cross__"><\/g>/, () => parts.crossPaths || ''), prefix))
    + `<g>${parts.points}</g>`
  // Les terres couvrent tout le monde : chaque carte est découpée à son cadre, sinon elle déborde sur sa voisine
  defs.push(`<clipPath id="${prefix}box"><rect width="${num(W)}" height="${num(H)}"/></clipPath>`)
  map = `<g clip-path="url(#${prefix}box)">${map}</g>`
  // Carte de droite du curseur : seule la partie à droite de la barre est visible
  if (parts.clipLeft !== null && parts.clipLeft !== undefined) {
    const x = num(W * parts.clipLeft / 100)
    defs.push(`<clipPath id="${prefix}clip"><rect x="${x}" y="0" width="${num(W - x)}" height="${num(H)}"/></clipPath>`)
    map = `<g clip-path="url(#${prefix}clip)">${map}</g>`
  }
  return { defs: defs.join(''), map, legend: `<g>${legend}</g>` }
}

const open = (W, H) => `<svg xmlns="http://www.w3.org/2000/svg" width="${num(W)}" height="${num(H)}" viewBox="0 0 ${num(W)} ${num(H)}">`

// Une seule carte
export function standalone({ width, height, defs, map, legend }) {
  return open(width, height) + (defs ? `<defs>${defs}</defs>` : '') + map + legend + '</svg>'
}

// Vue comparée : `panes` = [{ x, y, defs, map, legend, blend }] (x, y : position dans la zone), `bar` = x de la barre ou null
export function compose({ width, height, background, panes, bar }) {
  return open(width, height) + `<defs>${panes.map(p => p.defs).join('')}</defs>`
    + `<rect width="${num(width)}" height="${num(height)}" fill="${esc(background)}"/>`
    + panes.map(p => `<g transform="translate(${num(p.x)} ${num(p.y)})"${p.blend ? ` style="mix-blend-mode: ${p.blend}"` : ''}>${p.map}</g>`).join('')
    + panes.map(p => `<g transform="translate(${num(p.x)} ${num(p.y)})">${p.legend}</g>`).join('')
    + (bar === null ? '' : `<g><rect x="${num(bar - 1)}" y="0" width="2" height="${num(height)}" fill="#fff" stroke="rgba(0,0,0,0.35)"/>`
      + `<rect x="${num(bar - 15)}" y="${num(height / 2 - 10)}" width="30" height="20" rx="10" fill="#fff"/>`
      + `<path d="M${num(bar - 3)} ${num(height / 2 - 3.5)} L${num(bar - 6.2)} ${num(height / 2)} L${num(bar - 3)} ${num(height / 2 + 3.5)} M${num(bar + 3)} ${num(height / 2 - 3.5)} L${num(bar + 6.2)} ${num(height / 2)} L${num(bar + 3)} ${num(height / 2 + 3.5)}" fill="none" stroke="#555" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></g>`)
    + '</svg>'
}

// Ajoute au-dessus de l'image une ligne de titre (à gauche) et la date (à droite) ; rend { svg, height }
export function withTitle(svg, width, height, title, date) {
  const bar = 30
  const dark = getComputedStyle(document.documentElement).getPropertyValue('--text').trim()
  const bg = getComputedStyle(document.body).backgroundColor
  const font = getComputedStyle(document.body).fontFamily
  const inner = svg.replace('<svg ', `<svg y="${bar}" `)
  // Titre trop long pour la largeur : on le coupe (environ 7,5 px par caractère) pour ne pas recouvrir la date
  const room = Math.max(10, Math.floor((width - 130) / 7.5))
  if (title.length > room) title = title.slice(0, room - 1) + '…'
  return {
    height: height + bar,
    svg: open(width, height + bar)
      + `<rect width="${num(width)}" height="${bar}" fill="${esc(bg)}"/>`
      + `<text x="10" y="${bar / 2}" dominant-baseline="central" font-family="${esc(font)}" font-size="14" font-weight="600" fill="${esc(dark || '#222')}">${esc(title)}</text>`
      + `<text x="${num(width - 10)}" y="${bar / 2}" dominant-baseline="central" text-anchor="end" font-family="${esc(font)}" font-size="12" fill="${esc(dark || '#222')}" fill-opacity="0.6">${esc(date)}</text>`
      + inner + '</svg>',
  }
}

function save(blob, name) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}

export function downloadText(text, filename, type = 'text/plain') {
  save(new Blob([text], { type: `${type};charset=utf-8` }), filename)
}

export function downloadSvg(svg, name) {
  save(new Blob([svg], { type: 'image/svg+xml' }), `${name}.svg`)
}

// Les navigateurs limitent la taille d'un canvas (environ 16 384 px par côté, ~100 millions de pixels en tout)
const MAX_SIDE = 16000
const MAX_PIXELS = 100e6

export function downloadPng(svg, W, H, name, factor = 2) {
  return new Promise((resolve, reject) => {
    // On réduit le facteur plutôt que d'échouer sur une très grande carte
    factor = Math.min(factor, MAX_SIDE / W, MAX_SIDE / H, Math.sqrt(MAX_PIXELS / (W * H)))
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }))
    const img = new Image()
    img.onload = () => {
      try {
        const c = document.createElement('canvas')
        c.width = Math.max(1, Math.round(W * factor))
        c.height = Math.max(1, Math.round(H * factor))
        const g = c.getContext('2d')
        if (!g) throw new Error('canvas unavailable')
        g.drawImage(img, 0, 0, c.width, c.height)
        c.toBlob(b => {
          if (!b) return reject(new Error('The image is too large to be exported as PNG: use SVG'))
          save(b, `${name}.png`)
          resolve()
        }, 'image/png')
      } catch (e) {
        reject(e)
      } finally {
        URL.revokeObjectURL(url)
      }
    }
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('The image could not be rendered as PNG: use SVG')) }
    img.src = url
  })
}
