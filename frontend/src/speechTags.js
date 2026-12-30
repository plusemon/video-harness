// Mirrors the backend speech-tag / delivery-style rules so the editor can
// warn before a request is sent. The backend remains the source of truth.
export const ALLOWED_SPEECH_TAGS = ['laugh', 'sigh', 'short pause', 'breath']
export const MAX_TAGS_PER_LINE = 1
export const MAX_TAGS_PER_SCRIPT = 2
export const MAX_STYLE_CHARS = 60
export const MAX_STYLE_WORDS = 8

const TAG_RE = /<([^<>]+)>/g
const STYLE_RE = /^[A-Za-z0-9 ,.\-&'’/]+$/
const BOUNDARY_CHARS = new Set(
  " \t\r\n.,;:!?।؛،…—–-()[]{}\"'“”‘’/".split(''),
)

export function extractSpeechTags(text) {
  return [...String(text || '').matchAll(TAG_RE)].map((m) => m[1].trim().toLowerCase())
}

export function validateAudioLines(lines) {
  const issues = []
  let totalTags = 0
  ;(lines || []).forEach((line, index) => {
    const n = index + 1
    const text = String(line.bengali || '')
    const matches = [...text.matchAll(TAG_RE)]
    const tags = matches.map((m) => m[1].trim().toLowerCase())
    for (const tag of tags) {
      if (!ALLOWED_SPEECH_TAGS.includes(tag)) {
        issues.push({
          index,
          message: `Line ${n}: unsupported speech tag <${tag}>; allowed tags are ${ALLOWED_SPEECH_TAGS.map((t) => `<${t}>`).join(', ')}.`,
        })
      }
    }
    if (tags.length > MAX_TAGS_PER_LINE) {
      issues.push({
        index,
        message: `Line ${n}: uses ${tags.length} speech tags; at most ${MAX_TAGS_PER_LINE} per line is allowed.`,
      })
    }
    totalTags += tags.length
    matches.forEach((m, pos) => {
      const before = m.index > 0 ? text[m.index - 1] : ''
      const after = m.index + m[0].length < text.length ? text[m.index + m[0].length] : ''
      if (
        (before && !BOUNDARY_CHARS.has(before)) ||
        (after && !BOUNDARY_CHARS.has(after))
      ) {
        issues.push({
          index,
          message: `Line ${n}: speech tag <${m[1].trim().toLowerCase()}> must sit at a word or punctuation boundary, not glued inside a word.`,
        })
      }
      if (pos > 0) {
        const gap = text.slice(matches[pos - 1].index + matches[pos - 1][0].length, m.index)
        if (gap.trim() === '') {
          issues.push({
            index,
            message: `Line ${n}: speech tags must not be adjacent.`,
          })
        }
      }
    })
    const style = String(line.style || '').trim()
    if (style) {
      if (!STYLE_RE.test(style)) {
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
