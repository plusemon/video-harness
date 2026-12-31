import { stripSpeechTags as stripKnownSpeechTags } from './speechTags.js'

// Shared caption geometry and defaults. Positions are normalised 0..1 on the
// 1080x1920 reference canvas; sizes are reference-canvas pixels at 1080px wide.
export const CANVAS_W = 1080
export const CANVAS_H = 1920
export const SAFE_MARGIN = 90
export const MIN_HALF_WIDTH = 100
export const MIN_X = SAFE_MARGIN + MIN_HALF_WIDTH
export const MAX_X = CANVAS_W - SAFE_MARGIN - MIN_HALF_WIDTH

export const CAPTION_DEFAULTS = {
  bengali: {
    show: true,
    font: 'Noto Serif Bengali',
    size: 58,
    color: '#FFFFFF',
    outline_color: '#000000',
    outline_width: 2.5,
    shadow: 2,
    opacity: 1,
    x: 0.5,
    y: 0.5224,
    fade_ms: 300,
    anim_preset: 'fade',
    anim_intensity: 0.6,
    anim_exit: true,
  },
  urdu: {
    show: true,
    font: 'Noto Nastaliq Urdu',
    size: 44,
    color: '#FFE8D8',
    outline_color: '#000000',
    outline_width: 2,
    shadow: 1.5,
    opacity: 1,
    x: 0.5,
    y: 0.4776,
    fade_ms: 300,
    anim_preset: 'fade',
    anim_intensity: 0.6,
    anim_exit: true,
  },
}

// libass treats ASS Fontsize as full line height; these ratios convert em pixels
// to libass sizes and also set the matching CSS line-height.
export const FONT_LINE_HEIGHTS = {
  'Noto Serif Bengali': 1.594,
  'Noto Sans Bengali': 1.325,
  'Noto Nastaliq Urdu': 2.5,
  'Noto Naskh Arabic': 1.703,
  'Noto Kufi Arabic': 1.897,
  'Noto Sans Arabic': 2.112,
}

export function stripSpeechTags(text) {
  // Strip inline TTS vocal tags (e.g. <laugh>, <sigh>, [whispering]) for caption display only.
  // Matches the backend's strip_speech_tags() behavior via the shared registry.
  return stripKnownSpeechTags(text)
}

export function fontLineHeight(fontName, fonts) {
  for (const list of [fonts?.bengali, fonts?.urdu]) {
    const entry = list?.find?.((f) => f.name === fontName)
    if (entry?.line_height) return Number(entry.line_height)
  }
  return FONT_LINE_HEIGHTS[fontName] || 1.4
}

export const CAPTION_PRESETS = [
  {
    name: 'Classic',
    patch: {
      color: '#FFFFFF',
      outline_color: '#000000',
      outline_width: 2.5,
      shadow: 1.5,
      opacity: 1,
    },
  },
  {
    name: 'Soft',
    patch: {
      color: '#FFE8D8',
      outline_color: '#241509',
      outline_width: 2,
      shadow: 1.5,
      opacity: 0.95,
    },
  },
  {
    name: 'Bold',
    patch: {
      color: '#FFFFFF',
      outline_color: '#000000',
      outline_width: 5,
      shadow: 3,
      opacity: 1,
    },
  },
  {
    name: 'Minimal',
    patch: {
      color: '#FFFFFF',
      outline_color: '#000000',
      outline_width: 0,
      shadow: 0,
      opacity: 0.95,
    },
  },
]

export function captionConfig(settings, lang) {
  const defaults = CAPTION_DEFAULTS[lang]
  const prefix = `${lang}_`
  const num = (key) => {
    const value = Number(settings?.[prefix + key])
    return Number.isFinite(value) ? value : defaults[key]
  }
  return {
    show: settings?.[prefix + 'show'] !== false,
    font: settings?.[prefix + 'font'] || defaults.font,
    size: num('size'),
    color: settings?.[prefix + 'color'] || defaults.color,
    outline_color: settings?.[prefix + 'outline_color'] || defaults.outline_color,
    outline_width: num('outline_width'),
    shadow: num('shadow'),
    opacity: num('opacity'),
    x: num('x'),
    y: num('y'),
    fade_ms: num('fade_ms'),
    anim_preset: settings?.[prefix + 'anim_preset'] || defaults.anim_preset,
    anim_intensity: num('anim_intensity'),
    anim_exit:
      settings?.[prefix + 'anim_exit'] === undefined
        ? defaults.anim_exit
        : settings?.[prefix + 'anim_exit'] !== false,
  }
}

export function captionGeometry(cfg) {
  const xNorm = Number.isFinite(Number(cfg?.x)) ? Number(cfg.x) : 0.5
  const yNorm = Number.isFinite(Number(cfg?.y)) ? Number(cfg.y) : 0.5
  const x = Math.min(Math.max(xNorm * CANVAS_W, MIN_X), MAX_X)
  const y = Math.min(Math.max(yNorm * CANVAS_H, 0), CANVAS_H)
  const halfWidth = Math.max(
    MIN_HALF_WIDTH,
    Math.min(x - SAFE_MARGIN, CANVAS_W - SAFE_MARGIN - x),
  )
  return { x, y, halfWidth }
}
