// Palettes de couleurs testées en novembre 2026 pour les flowmaps, la heatmap et les voisins.
// Ce fichier n'est utilisé nulle part : il garde la trace des essais. Les couleurs retenues sont dans
// frontend/src/lib/colors.js de la branche main.
//
// Contraintes : lisible sur la carte claire et la carte sombre, même palette dans les deux modes,
// flowmaps différentes de la heatmap, voisins en vert, pas de rouge pour les flowmaps.
import * as d3 from 'd3'

// Flowmaps : t va de 0 (départ, jour de l'observation) à 1 (fin du trajet)
export const FLOWMAP_TESTS = {
  // RETENU : magma inversé, de violet (pas trop sombre) à pêche
  magmaInverse: t => d3.interpolateMagma(0.38 + 0.47 * t),

  magmaTronque: t => d3.interpolateMagma(0.8 - 0.5 * t), // pêche vers violet (sens d'origine)
  cividis: t => d3.interpolateCividis(t),
  rdpu: t => d3.interpolateRdPu(t),
  rdpuRose: t => d3.interpolateRdPu(0.15 + 0.5 * t), // reste dans les roses
  vertAmbre: d3.piecewise(d3.interpolateLab, ['#1b7a3d', '#8cc63f', '#f59e0b']),
  vertMagenta: d3.piecewise(d3.interpolateLab, ['#1fa054', '#9bd13f', '#e0399a']), // jugé moche
  jauneVert: d3.piecewise(d3.interpolateLab, ['#ffe94d', '#6cc24a', '#1b7a3d']),
  citronVioletVert: d3.piecewise(d3.interpolateLab, ['#d4f23c', '#2fc47a', '#7a45d6']),
  orangeTurquoise: ['#ff8068', '#c4f2ff'], // départ orange (logo), fin bleu glace
  // Bons contrastes sur les deux fonds, mais jugées trop jaunes ou pas assez distinctes
  or: d3.piecewise(d3.interpolateRgb, ['#f7c400', '#d99100', '#a86a00']), // très lisible, garde en coin
  bronze: d3.piecewise(d3.interpolateRgb, ['#d8ad72', '#b27f47', '#855829']),
  // Bleus : se confondent avec la mer en mode sombre
  bleuClair: d3.piecewise(d3.interpolateRgb, ['#deebf7', '#9ecae1', '#3182bd']),
  cobalt: d3.piecewise(d3.interpolateRgb, ['#2f7dff', '#1a45d9', '#0b1f8c']),
}

// Heatmap (grille mois x années et densité des croisements sur la carte)
export const HEATMAP_TESTS = {
  // RETENU : rose soutenu puis les bleus de schemePuBu[9] (sans ses deux premières couleurs, trop pâles)
  roseBleu: d3.piecewise(d3.interpolateRgb, ['#f2bcd8', ...d3.schemePuBu[9].slice(2)]),

  puBu: d3.piecewise(d3.interpolateRgb, d3.schemePuBu[9]),
  cividis: t => d3.interpolateCividis(t), // très lisible, jaune pour les valeurs fortes
  magmaTronque: t => d3.interpolateMagma(0.3 + 0.5 * t), // palette d'origine (violet, rose, pêche)
  rdpuOrigine: t => d3.interpolateRdPu(0.2 + 0.8 * t), // ancienne échelle claire
  bleus: t => d3.interpolateBlues(0.2 + 0.65 * t),
  or: d3.piecewise(d3.interpolateRgb, ['#f7c400', '#d99100', '#a86a00']), // bien sur la carte, peu de nuances dans la grille
  cobalt: d3.piecewise(d3.interpolateRgb, ['#2f7dff', '#1a45d9', '#0b1f8c']),
}

// Voisins (correspondances possibles, weight de 0 à 1)
export const NEIGHBOR_TESTS = {
  // RETENU : interpolateBuGn, en partant de 0.2 pour que les voisins faibles restent visibles
  buGn: weight => d3.interpolateBuGn(0.2 + 0.8 * Math.sqrt(weight)),

  ylOrRd: weight => d3.interpolateYlOrRd(0.35 + 0.65 * Math.sqrt(weight)), // ancienne échelle (orange)
}

// Stations (nombre d'observations), mode sombre : l'échelle d'origine finissait en orange
export const STATIONS_DARK_TESTS = {
  // RETENU : turquoise, vert d'eau, jaune-vert très doux
  vertDoux: d3.interpolateRgbBasis(['#6fe0d0', '#9ae6b4', '#e3ee8c']),

  origine: d3.interpolateRgbBasis(['#6fe0d0', '#9ae6b4', '#faf089', '#fbd38d', '#ff9d76']),
}

// Fond de la carte en mode sombre : éclairci un peu
//   mer (--sea) #2c3e50 -> #3a5068, zone bleu acier #4f7c9d -> #5b88aa
