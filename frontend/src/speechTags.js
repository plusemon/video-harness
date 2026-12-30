// Mirrors the backend speech-tag / delivery-style rules so the editor can
// warn before a request is sent. The backend remains the source of truth.
// Tag metadata is loaded from the shared JSON registry used by Python too.
import registry from '../../shared/speech_tags.json'

export const TAG_CATEGORIES = registry.categories || []
export const TAG_REGISTRY = registry.tags || []
export const ALLOWED_SPEECH_TAGS = TAG_REGISTRY.map((tag) => tag.id)
export const MAX_TAGS_PER_LINE = 1
export const MAX_TAGS_PER_SCRIPT = 3
export const MAX_STYLE_CHARS = 60
export const MAX_STYLE_WORDS = 8

const ANGLE_RE = /<([^<>]+)>/g
const SQUARE_RE = /\[([^\[\]]+)\]/g
const STYLE_RE = /^[A-Za-z0-9 ,.\-&'’/]+$/
const BOUNDARY_CHARS = new Set(
  " \t\r\n.,;:!?।؛،…—–-()[]{}\"'“”‘’/<>".split(''),
)

function normalizeKey(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[\s_-]+/g, ' ')
    .trim()
}

const TAG_LOOKUP = (() => {
  const lookup = new Map()
  TAG_REGISTRY.forEach((item) => {
    lookup.set(normalizeKey(item.id), item.id)
    ;(item.aliases || []).forEach((alias) => {
      const key = normalizeKey(alias)
      if (!lookup.has(key)) lookup.set(key, item.id)
    })
  })
  return lookup
})()

export function tagMetadata(tag) {
  const canonical = TAG_LOOKUP.get(normalizeKey(tag))
  return canonical ? TAG_REGISTRY.find((item) => item.id === canonical) || null : null
}

export function scanSpeechTags(text) {
  const source = String(text || '')
  const tokens = []
  for (const match of source.matchAll(ANGLE_RE)) {
    const raw = match[1]
    tokens.push({
      start: match.index,
      end: match.index + match[0].length,
      raw,
      normalized: normalizeKey(raw),
      canonical: TAG_LOOKUP.get(normalizeKey(raw)) || null,
      bracket: '<',
    })
  }
  for (const match of source.matchAll(SQUARE_RE)) {
    const raw = match[1]
    const canonical = TAG_LOOKUP.get(normalizeKey(raw)) || null
    if (!canonical) continue
    tokens.push({
      start: match.index,
      end: match.index + match[0].length,
      raw,
      normalized: normalizeKey(raw),
      canonical,
      bracket: '[',
    })
  }
  tokens.sort((a, b) => a.start - b.start)
  return tokens
}

export function hasSpeechTags(text) {
  return scanSpeechTags(text).length > 0
}

export function extractSpeechTags(text) {
  return scanSpeechTags(text)
    .map((token) => token.canonical)
    .filter(Boolean)
}

export function stripSpeechTags(text) {
  const source = String(text || '')
  const tokens = scanSpeechTags(source)
  if (!tokens.length) return source
  let out = ''
  let cursor = 0
  tokens.forEach((token) => {
    out += source.slice(cursor, token.start) + ' '
    cursor = token.end
  })
  out += source.slice(cursor)
  return out.replace(/\s+/g, ' ').trim()
}

export function validateAudioLines(lines) {
  const issues = []
  let totalTags = 0
  ;(lines || []).forEach((line, index) => {
    const n = index + 1
    const text = String(line.bengali || '')
    const tokens = scanSpeechTags(text)
    tokens.forEach((token) => {
      if (!token.canonical) {
        issues.push({
          index,
          message: `Line ${n}: unsupported speech tag <${token.normalized}>; use one of the 40 supported tags.`,
        })
      }
    })
    if (tokens.length > MAX_TAGS_PER_LINE) {
      issues.push({
        index,
        message: `Line ${n}: uses ${tokens.length} speech tags; at most ${MAX_TAGS_PER_LINE} per line is allowed.`,
      })
    }
    totalTags += tokens.length
    tokens.forEach((token, pos) => {
      const before = token.start > 0 ? text[token.start - 1] : ''
      const after = token.end < text.length ? text[token.end] : ''
      if (
        (before && !BOUNDARY_CHARS.has(before)) ||
        (after && !BOUNDARY_CHARS.has(after))
      ) {
        issues.push({
          index,
          message: `Line ${n}: speech tag <${token.canonical || token.normalized}> must sit at a word or punctuation boundary, not glued inside a word.`,
        })
      }
      if (pos > 0) {
        const previous = tokens[pos - 1]
        const gap = text.slice(previous.end, token.start)
        if (!/[A-Za-z0-9\u00C0-\uFFFF]/.test(gap)) {
          issues.push({
            index,
            message: `Line ${n}: speech tags must not be adjacent.`,
          })
        }
      }
    })
    if (hasSpeechTags(line.urdu)) {
      issues.push({
        index,
        message: `Line ${n}: Urdu translation must not contain speech tags.`,
      })
    }
    const style = String(line.style || '').trim()
    if (style) {
      if (hasSpeechTags(style)) {
        issues.push({
          index,
          message: `Line ${n}: delivery style must not contain speech tags.`,
        })
      } else if (!STYLE_RE.test(style)) {
        issues.push({
          index,
          message: `Line ${n}: delivery style must be written in short English (Latin letters only).`,
        })
      } else if (style.length > MAX_STYLE_CHARS) {
        issues.push({
          index,
          message: `Line ${n}: delivery style is ${style.length} characters; keep it under ${MAX_STYLE_CHARS}.`,
        })
      } else if (style.split(/\s+/).length > MAX_STYLE_WORDS) {
        issues.push({
          index,
          message: `Line ${n}: delivery style uses ${style.split(/\s+/).length} words; keep it to ${MAX_STYLE_WORDS} or fewer.`,
        })
      }
    }
  })
  if (totalTags > MAX_TAGS_PER_SCRIPT) {
    issues.push({
      index: 0,
      message: `Script uses ${totalTags} speech tags; at most ${MAX_TAGS_PER_SCRIPT} in the whole script is allowed.`,
    })
  }
  return issues
}

export function lintAudioLines(lines) {
  const warnings = []
  const list = lines || []
  const allTags = []
  list.forEach((line, index) => {
    const tags = extractSpeechTags(line.bengali)
    allTags.push(...tags)
    if (!tags.length) return
    if (index === 0 || index === list.length - 1) {
      const label = index === 0 ? 'hook' : 'final'
      warnings.push(
        `Line ${index + 1}: tag <${tags[0]}> on the ${label} line — keep it only if essential.`,
      )
    }
    tags.forEach((tag) => {
      const meta = tagMetadata(tag)
      if (meta?.sustained) {
        warnings.push(
          `Line ${index + 1}: <${tag}> is a sustained delivery; the style field is usually more reliable for a whole line.`,
        )
      }
    })
  })
  const duplicateGroups = [
    ['laugh', 'laughter'],
    ['chuckle', 'chuckles'],
    ['sigh', 'sighs'],
    ['whispering', 'whispers'],
  ]
  const used = new Set(allTags)
  duplicateGroups.forEach((group) => {
    const present = group.filter((tag) => used.has(tag))
    if (present.length > 1) {
      warnings.push(
        `Script mixes near-duplicate tags ${present.map((t) => `<${t}>`).join(' and ')}; pick one variant.`,
      )
    }
  })
  return warnings
}
