
const esc = text => String(text ?? '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
const num = value => Math.round(value * 100) / 100

export class SvgContext {
  constructor() {
    this.out = []
    this.fillStyle = '#000'
    this.strokeStyle = '#000'
    this.lineWidth = 1
    this.globalAlpha = 1
    this.matrix = [1, 0, 0, 1, 0, 0]
    this.arcs = []
  }
  setTransform(scaleX, skewY, skewX, scaleY, moveX, moveY) { this.matrix = [scaleX, skewY, skewX, scaleY, moveX, moveY] }
  beginPath() { this.arcs = [] }
  arc(x, y, radius) { this.arcs.push([x, y, radius]) }
  circles(fill) {
    const [scaleX, , , scaleY, moveX, moveY] = this.matrix
    for (const [x, y, radius] of this.arcs) {
      const base = `cx="${num(scaleX * x + moveX)}" cy="${num(scaleY * y + moveY)}" r="${num(scaleX * radius)}"`
      const opacityAttribute = this.globalAlpha < 1 ? ` opacity="${this.globalAlpha}"` : ''
      this.out.push(fill
        ? `<circle ${base} fill="${esc(this.fillStyle)}"${opacityAttribute}/>`
        : `<circle ${base} fill="none" stroke="${esc(this.strokeStyle)}" stroke-width="${num(this.lineWidth * scaleX)}"${opacityAttribute}/>`)
    }
  }
  fill() { this.circles(true) }
  stroke() { this.circles(false) }
}

function gradientStops(css) {
  const gradientMatch = /linear-gradient\((.*)\)/.exec(css)
  if (!gradientMatch) {
    return null
  }
  const parts = []
  let depth = 0, current = ''
  for (const character of gradientMatch[1]) {
    if (character === '(') {
      depth++
    }
    if (character === ')') {
      depth--
    }
    if (character === ',' && depth === 0) {
      parts.push(current.trim())
      current = ''
    } else {
      current += character
    }
  }
  parts.push(current.trim())
  if (/^(to |[\d.]+deg)/.test(parts[0])) {
    parts.shift()
  }
  return parts.map((part, position) => {
    const stopMatch = /^(.*?)\s+([\d.]+)%$/.exec(part)
    return { color: stopMatch ? stopMatch[1] : part, at: stopMatch ? +stopMatch[2] : (parts.length > 1 ? 100 * position / (parts.length - 1) : 0) }
  })
}

function legendToSvg(root, origin, defs, prefix) {
  const legends = root.querySelector('.legends')
  if (!legends) {
    return ''
  }
  const out = []
  const relativeTo = rect => ({ x: rect.left - origin.left, y: rect.top - origin.top, width: rect.width, height: rect.height })
  const box = relativeTo(legends.getBoundingClientRect())
  const legendStyle = getComputedStyle(legends)
  out.push(`<rect x="${num(box.x)}" y="${num(box.y)}" width="${num(box.width)}" height="${num(box.height)}" fill="${esc(legendStyle.backgroundColor)}"/>`)
  let gradientCount = 0
  const walk = parent => {
    for (const node of parent.childNodes) {
      if (node.nodeType === 3) {
        const text = node.textContent.replace(/\s+/g, ' ').trim()
        if (!text) {
          continue
        }
        const range = document.createRange()
        range.selectNodeContents(node)
        const area = relativeTo(range.getBoundingClientRect())
        const style = getComputedStyle(node.parentElement)
        const anchor = style.textAlign === 'right' ? 'end' : 'start'
        const x = anchor === 'end' ? area.x + area.width : area.x
        out.push(`<text x="${num(x)}" y="${num(area.y + area.height / 2)}" dominant-baseline="central" text-anchor="${anchor}" font-family="${esc(style.fontFamily)}" font-size="${style.fontSize}" font-weight="${style.fontWeight}" fill="${esc(style.color)}">${esc(text)}</text>`)
      } else if (node.nodeType === 1) {
        const style = getComputedStyle(node)
        const area = relativeTo(node.getBoundingClientRect())
        if (node.classList.contains('bar')) {
          const stops = gradientStops(style.backgroundImage)
          const id = `${prefix}lg${++gradientCount}`
          if (stops) {
            defs.push(`<linearGradient id="${id}" x1="0" x2="1" y1="0" y2="0">${stops.map(stop => `<stop offset="${stop.at}%" stop-color="${esc(stop.color)}"/>`).join('')}</linearGradient>`)
          }
          out.push(`<rect x="${num(area.x)}" y="${num(area.y)}" width="${num(area.width)}" height="${num(area.height)}" fill="${stops ? `url(#${id})` : esc(style.backgroundColor)}"/>`)
        } else {
          walk(node)
        }
      }
    }
  }
  walk(legends)
  return out.join('')
}

const shorten = svg => svg.replace(/ d="([^"]*)"/g, (_, pathData) => ` d="${pathData.replace(/(\d+\.\d)\d+/g, '$1').replace(/\.0(?!\d)/g, '')}"`)

function prefixIds(xml, prefix) {
  if (!prefix) {
    return xml
  }
  return xml.replace(/ id="([^"]+)"/g, ` id="${prefix}$1"`).replace(/url\(#([^)]+)\)/g, `url(#${prefix}$1)`)
}

export function buildParts(parts) {
  const { width, height } = parts
  const prefix = parts.prefix ?? ''
  const [mapScale, shiftX, shiftY] = parts.matrix
  const clone = parts.svgEl.cloneNode(true)
  clone.removeAttribute('style')
  clone.removeAttribute('class')
  clone.setAttribute('x', 0)
  clone.setAttribute('y', 0)
  clone.setAttribute('width', num(width))
  clone.setAttribute('height', num(height))
  const FLOWS = '__flows__'
  if (parts.flowPaths) {
    const marker = document.createElementNS('http://www.w3.org/2000/svg', 'g')
    marker.setAttribute('id', FLOWS)
    clone.appendChild(marker)
  }
  if (parts.analysisSvgEl) {
    for (const node of parts.analysisSvgEl.childNodes) {
      clone.appendChild(node.cloneNode(true))
    }
  }
  const defs = []
  const origin = parts.wrapperEl.getBoundingClientRect()
  const legend = legendToSvg(parts.wrapperEl, origin, defs, prefix)
  const mapStyle = parts.mapStyle
  let map = (`<rect width="${num(width)}" height="${num(height)}" fill="${esc(parts.sea)}"/>`
    + `<g transform="matrix(${mapScale} 0 0 ${mapScale} ${num(shiftX)} ${num(shiftY)})">`
    + `<path d="${parts.land}" fill="${esc(mapStyle.land)}" stroke="${esc(mapStyle.landStroke)}" stroke-width="${1 / mapScale}"/>`
    + `<path d="${parts.borders}" fill="none" stroke="${esc(mapStyle.border)}" stroke-width="${0.5 / mapScale}" stroke-dasharray="${3 / mapScale} ${2 / mapScale}"/>`
    + `</g>`)
    + shorten(prefixIds(new XMLSerializer().serializeToString(clone).replace(/ xmlns="[^"]*"/, '').replace(/<g id="__flows__"\s*\/>|<g id="__flows__"><\/g>/, () => parts.flowPaths || ''), prefix))
    + `<g>${parts.points}</g>`
  defs.push(`<clipPath id="${prefix}box"><rect width="${num(width)}" height="${num(height)}"/></clipPath>`)
  map = `<g clip-path="url(#${prefix}box)">${map}</g>`
  return { defs: defs.join(''), map, legend: `<g>${legend}</g>` }
}

const open = (width, height) => `<svg xmlns="http://www.w3.org/2000/svg" width="${num(width)}" height="${num(height)}" viewBox="0 0 ${num(width)} ${num(height)}">`

export function standalone({ width, height, defs, map, legend }) {
  return open(width, height) + (defs ? `<defs>${defs}</defs>` : '') + map + legend + '</svg>'
}

export function compose({ width, height, background, panes }) {
  return open(width, height) + `<defs>${panes.map(p => p.defs).join('')}</defs>`
    + `<rect width="${num(width)}" height="${num(height)}" fill="${esc(background)}"/>`
    + panes.map(p => `<g transform="translate(${num(p.x)} ${num(p.y)})">${p.map}</g>`).join('')
    + panes.map(p => `<g transform="translate(${num(p.x)} ${num(p.y)})">${p.legend}</g>`).join('')
    + '</svg>'
}

export function withTitle(svg, width, height, title, date) {
  const lines = Array.isArray(title) ? title : [title]
  const lineHeight = 22
  const bar = 8 + lines.length * lineHeight
  const dark = getComputedStyle(document.documentElement).getPropertyValue('--text').trim()
  const bg = getComputedStyle(document.body).backgroundColor
  const font = getComputedStyle(document.body).fontFamily
  const inner = svg.replace('<svg ', `<svg y="${bar}" `)
  const room = Math.max(10, Math.floor((width - 130) / 7.5))
  const texts = lines.map((line, lineNumber) => {
    if (line.length > room) {
      line = line.slice(0, room - 1) + '…'
    }
    const y = 4 + lineHeight * lineNumber + lineHeight / 2
    return `<text x="10" y="${y}" dominant-baseline="central" font-family="${esc(font)}" font-size="14" font-weight="600" fill="${esc(dark || '#222')}">${esc(line)}</text>`
  }).join('')
  return {
    height: height + bar,
    svg: open(width, height + bar)
      + `<rect width="${num(width)}" height="${bar}" fill="${esc(bg)}"/>`
      + texts
      + `<text x="${num(width - 10)}" y="${4 + lineHeight / 2}" dominant-baseline="central" text-anchor="end" font-family="${esc(font)}" font-size="12" fill="${esc(dark || '#222')}" fill-opacity="0.6">${esc(date)}</text>`
      + inner + '</svg>',
  }
}

function save(blob, name) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(link.href), 2000)
}

export function downloadSvg(svg, name) {
  save(new Blob([svg], { type: 'image/svg+xml' }), `${name}.svg`)
}

const MAX_SIDE = 16000
const MAX_PIXELS = 100e6

export function downloadPng(svg, width, height, name, factor = 2) {
  return new Promise((resolve, reject) => {
    factor = Math.min(factor, MAX_SIDE / width, MAX_SIDE / height, Math.sqrt(MAX_PIXELS / (width * height)))
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }))
    const image = new Image()
    image.onload = () => {
      try {
        const canvas = document.createElement('canvas')
        canvas.width = Math.max(1, Math.round(width * factor))
        canvas.height = Math.max(1, Math.round(height * factor))
        const drawing = canvas.getContext('2d')
        if (!drawing) {
          throw new Error('canvas unavailable')
        }
        drawing.drawImage(image, 0, 0, canvas.width, canvas.height)
        canvas.toBlob(blob => {
          if (!blob) {
            reject(new Error('The image is too large to be exported as PNG: use SVG'))
          } else {
            save(blob, `${name}.png`)
            resolve()
          }
        }, 'image/png')
      } catch (error) {
        reject(error)
      } finally {
        URL.revokeObjectURL(url)
      }
    }
    image.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new Error('The image could not be rendered as PNG: use SVG'))
    }
    image.src = url
  })
}
