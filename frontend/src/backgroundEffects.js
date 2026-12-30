// Background cinematic motion helpers shared by the Studio controls and the
// live preview. The backend remains the source of truth for rendering; the
// catalog and mood map normally arrive from /api/health, with these copies as
// an offline-first fallback.

export const FALLBACK_BACKGROUND_EFFECTS = [
  { id: 'auto', label: 'Auto (follows mood)', description: "Picks a motion preset from the script's mood." },
  { id: 'off', label: 'Off — static', description: 'No camera movement; the background stays still.' },
  { id: 'classic_ken_burns', label: 'Classic Ken Burns', description: 'Gentle zoom toward the centre, then holds.' },
  { id: 'slow_push', label: 'Slow Push-In', description: 'Calm, continuous zoom toward the centre.' },
  { id: 'pull_back', label: 'Pull-Back Reveal', description: 'Starts close and slowly reveals the full frame.' },
  { id: 'pan_left', label: 'Pan Left', description: 'A slow, steady glide across the frame.' },
  { id: 'pan_right', label: 'Pan Right', description: 'A slow, steady glide in the opposite direction.' },
  { id: 'diagonal_drift', label: 'Diagonal Drift', description: 'A gentle diagonal glide with light zoom.' },
  { id: 'breathing_zoom', label: 'Breathing Zoom', description: 'A very slow zoom in and out, like breathing.' },
]

export const FALLBACK_MOOD_RULES = [
  { mood: 'calm', keywords: ['calm', 'peaceful', 'serene', 'gentle', 'quiet', 'silent', 'soft'], effect: 'slow_push' },
  { mood: 'sad', keywords: ['sad', 'melanchol', 'lonely', 'loneliness', 'longing', 'grief', 'heartbreak', 'lost', 'sorrow'], effect: 'pan_left' },
  { mood: 'hopeful', keywords: ['hope', 'hopeful', 'love', 'romantic', 'joy', 'uplifting', 'warm'], effect: 'pull_back' },
  { mood: 'intense', keywords: ['intense', 'angry', 'anger', 'anxious', 'anxiety', 'fear', 'dramatic', 'storm', 'chaos', 'urgent'], effect: 'classic_ken_burns' },
  { mood: 'dreamy', keywords: ['dream', 'mysterious', 'ethereal', 'reflective', 'surreal', 'magical'], effect: 'breathing_zoom' },
  { mood: 'nostalgic', keywords: ['nostalg', 'wistful', 'memory', 'remember', 'yearning', 'bittersweet'], effect: 'pan_right' },
  { mood: 'epic', keywords: ['epic', 'triumph', 'confident', 'rebel', 'heroic', 'triumphant'], effect: 'diagonal_drift' },
]

export const DEFAULT_AUTO_EFFECT = 'slow_push'

const KNOWN_IDS = new Set(FALLBACK_BACKGROUND_EFFECTS.map((item) => item.id))

export function effectLabel(effect, catalog = FALLBACK_BACKGROUND_EFFECTS) {
  return (catalog || FALLBACK_BACKGROUND_EFFECTS).find((item) => item.id === effect)?.label || effect
}

/** Resolve Auto deterministically from the script mood (same rules as Python). */
export function resolveBackgroundEffect(effect, mood, rules = FALLBACK_MOOD_RULES) {
  const wanted = String(effect || 'auto').trim().toLowerCase()
  const safe = KNOWN_IDS.has(wanted) ? wanted : 'auto'
  if (safe !== 'auto') return safe
  const text = String(mood || '').trim().toLowerCase()
  if (text) {
    for (const rule of rules || FALLBACK_MOOD_RULES) {
      if ((rule.keywords || []).some((keyword) => text.includes(String(keyword)))) {
        return rule.effect
      }
    }
  }
  return DEFAULT_AUTO_EFFECT
}

export function resolvedMoodBucket(effect, mood, rules = FALLBACK_MOOD_RULES) {
  if (effect !== 'auto') return ''
  const text = String(mood || '').trim().toLowerCase()
  if (!text) return ''
  for (const rule of rules || FALLBACK_MOOD_RULES) {
    if ((rule.keywords || []).some((keyword) => text.includes(String(keyword)))) {
      return rule.mood || ''
    }
  }
  return ''
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value))
}

/**
 * Approximate the FFmpeg camera move as a CSS transform for the live preview.
 * `time` is the current scrubber position (or a short demo clock before audio
 * exists) and `duration` is the full rendered duration.
 */
export function backgroundTransform(effect, intensity, time, duration) {
  const resolved = effect === 'auto' ? DEFAULT_AUTO_EFFECT : effect
  if (!resolved || resolved === 'off') return 'none'

  const i = clamp(Number(intensity) || 1, 0.5, 1.5)
  const total = Math.max(0.001, Number(duration) || 1)
  const t = Math.max(0, Number(time) || 0)
  const p = clamp(t / total, 0, 1)
  const rangePct = (zoom) => ((zoom - 1) / (2 * zoom)) * 100

  let zoom = 1
  let tx = 0
  let ty = 0

  switch (resolved) {
    case 'classic_ken_burns':
      zoom = Math.min(1 + 0.0008 * i * 30 * t, 1 + 0.12 * i)
      break
    case 'slow_push':
      zoom = 1 + 0.12 * i * p
      break
    case 'pull_back':
      zoom = 1 + 0.12 * i * (1 - p)
      break
    case 'pan_left': {
      zoom = 1 + 0.12 * i
      tx = rangePct(zoom) * (1 - 2 * p)
      break
    }
    case 'pan_right': {
      zoom = 1 + 0.12 * i
      tx = rangePct(zoom) * (2 * p - 1)
      break
    }
    case 'diagonal_drift': {
      zoom = 1 + 0.12 * i
      const r = rangePct(zoom)
      tx = r * (1 - 2 * p)
      ty = r * (1 - 2 * p)
      break
    }
    case 'breathing_zoom':
      zoom = 1.02 + 0.05 * i * (0.5 - 0.5 * Math.cos((2 * Math.PI * t) / 6))
      break
    default:
      zoom = 1 + 0.12 * i * p
  }

  return `scale(${zoom.toFixed(5)}) translate(${tx.toFixed(4)}%, ${ty.toFixed(4)}%)`
}
