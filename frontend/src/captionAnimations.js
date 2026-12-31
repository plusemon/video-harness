// Caption animation preview compiler. Mirrors caption_animations.py and the
// keyframes in shared/caption_animations.json so the live preview and the
// burned-in ASS captions animate identically.

export const CAPTION_ANIMATION_FALLBACK = 'fade'
const MAX_ANIMATION_SHARE = 0.8

export const FALLBACK_CAPTION_ANIMATIONS = [
  {
    id: 'none',
    label: 'None',
    description: 'Caption appears and disappears instantly.',
    default_duration_ms: 300,
    default_intensity: 0.6,
    supports_exit: false,
    enter: [],
    exit: [],
  },
  {
    id: 'fade',
    label: 'Fade',
    description: 'Classic opacity fade in and out.',
    default_duration_ms: 300,
    default_intensity: 0.6,
    supports_exit: true,
    enter: [{ at: 0, opacity: 0 }, { at: 1, opacity: 1 }],
    exit: [{ at: 0, opacity: 1 }, { at: 1, opacity: 0 }],
  },
  {
    id: 'rise',
    label: 'Rise Up',
    description: 'Caption lifts into place while fading in.',
    default_duration_ms: 380,
    default_intensity: 0.6,
    supports_exit: true,
    enter: [
      { at: 0, opacity: 0, dy: 40 },
      { at: 1, opacity: 1, dy: 0 },
    ],
    exit: [{ at: 0, opacity: 1 }, { at: 1, opacity: 0 }],
  },
  {
    id: 'pop',
    label: 'Pop',
    description: 'Caption pops up from slightly smaller while fading in.',
    default_duration_ms: 360,
    default_intensity: 0.6,
    supports_exit: true,
    enter: [
      { at: 0, opacity: 0, scale: 0.82 },
      { at: 1, opacity: 1, scale: 1 },
    ],
    exit: [
      { at: 0, opacity: 1, scale: 1 },
      { at: 1, opacity: 0, scale: 0.94 },
    ],
  },
  {
    id: 'slide_left',
    label: 'Slide from Left',
    description: 'Caption slides in from the left edge while fading in.',
    default_duration_ms: 420,
    default_intensity: 0.6,
    supports_exit: true,
    enter: [
      { at: 0, opacity: 0, dx: -80 },
      { at: 1, opacity: 1, dx: 0 },
    ],
    exit: [{ at: 0, opacity: 1 }, { at: 1, opacity: 0 }],
  },
  {
    id: 'slide_right',
    label: 'Slide from Right',
    description: 'Caption slides in from the right edge while fading in.',
    default_duration_ms: 420,
    default_intensity: 0.6,
    supports_exit: true,
    enter: [
      { at: 0, opacity: 0, dx: 80 },
      { at: 1, opacity: 1, dx: 0 },
    ],
    exit: [{ at: 0, opacity: 1 }, { at: 1, opacity: 0 }],
  },
  {
    id: 'blur_in',
    label: 'Blur In',
    description: 'Caption sharpens into focus while fading in.',
    default_duration_ms: 450,
    default_intensity: 0.6,
    supports_exit: true,
    enter: [
      { at: 0, opacity: 0, blur: 10 },
      { at: 1, opacity: 1, blur: 0 },
    ],
    exit: [
      { at: 0, opacity: 1, blur: 0 },
      { at: 1, opacity: 0, blur: 6 },
    ],
  },
  {
    id: 'zoom_out',
    label: 'Zoom Out',
    description: 'Caption settles down from a slightly larger size.',
    default_duration_ms: 400,
    default_intensity: 0.6,
    supports_exit: true,
    enter: [
      { at: 0, opacity: 0, scale: 1.18 },
      { at: 1, opacity: 1, scale: 1 },
    ],
    exit: [
      { at: 0, opacity: 1, scale: 1 },
      { at: 1, opacity: 0, scale: 0.94 },
    ],
  },
]

export function findCaptionAnimation(catalog, id) {
  const list = catalog?.length ? catalog : FALLBACK_CAPTION_ANIMATIONS
  const wanted = String(id || '').trim().toLowerCase()
  return (
    list.find((item) => item.id === wanted) ||
    list.find((item) => item.id === CAPTION_ANIMATION_FALLBACK) ||
    list[0]
  )
}

export function captionAnimationDurations(enterMs, exitMs, segmentMs) {
  const seg = Math.max(0, Number(segmentMs) || 0)
  const enter = Math.max(0, Number(enterMs) || 0)
  const exit = Math.max(0, Number(exitMs) || 0)
  const total = enter + exit
  if (seg <= 0 || total <= 0) return [0, 0]
  const budget = seg * MAX_ANIMATION_SHARE
  if (total <= budget) return [enter, exit]
  const scale = budget / total
  return [enter * scale, exit * scale]
}

function clamp01(value) {
  return Math.min(1, Math.max(0, value))
}

function trackValue(keyframe, key, intensity) {
  if (!keyframe) return key === 'opacity' || key === 'scale' ? 1 : 0
  const raw = Number(keyframe[key])
  if (key === 'opacity') return clamp01(Number.isFinite(raw) ? raw : 1)
  if (key === 'scale') {
    const scale = Number.isFinite(raw) ? raw : 1
    return 1 + (scale - 1) * intensity
  }
  if (key === 'blur') return Math.max(0, (Number.isFinite(raw) ? raw : 0) * intensity)
  // dx / dy
  return (Number.isFinite(raw) ? raw : 0) * intensity
}

function lerp(a, b, t) {
  return a + (b - a) * t
}

function sampleKeyframe(a, b, t, intensity) {
  return {
    opacity: lerp(trackValue(a, 'opacity', intensity), trackValue(b, 'opacity', intensity), t),
    scale: lerp(trackValue(a, 'scale', intensity), trackValue(b, 'scale', intensity), t),
    blur: lerp(trackValue(a, 'blur', intensity), trackValue(b, 'blur', intensity), t),
    dx: lerp(trackValue(a, 'dx', intensity), trackValue(b, 'dx', intensity), t),
    dy: lerp(trackValue(a, 'dy', intensity), trackValue(b, 'dy', intensity), t),
  }
}

function keyframeState(kf, intensity) {
  return {
    opacity: trackValue(kf, 'opacity', intensity),
    scale: trackValue(kf, 'scale', intensity),
    blur: trackValue(kf, 'blur', intensity),
    dx: trackValue(kf, 'dx', intensity),
    dy: trackValue(kf, 'dy', intensity),
  }
}

/**
 * Return the caption's animated state at `elapsedMs` within its segment.
 * Positions dx/dy are in 1080px reference-canvas pixels; callers scale them.
 */
export function sampleCaptionAnimation(
  preset,
  { elapsedMs = 0, segmentMs = 0, durationMs = 300, intensity = 0.6, exitEnabled = true } = {},
) {
  const finalState = { opacity: 1, scale: 1, blur: 0, dx: 0, dy: 0 }
  if (!preset || preset.id === 'none') return finalState

  const amount = clamp01(Number(intensity))
  const enter = Array.isArray(preset.enter) ? preset.enter : []
  const exit =
    exitEnabled && preset.supports_exit && Array.isArray(preset.exit) ? preset.exit : []
  const [enterMs, exitMs] = captionAnimationDurations(
    enter.length ? durationMs : 0,
    exit.length ? durationMs : 0,
    segmentMs,
  )

  const elapsed = Math.max(0, Number(elapsedMs) || 0)
  const firstEnter = enter[0]
  const lastEnter = enter[enter.length - 1]

  let state = enter.length ? keyframeState(lastEnter, amount) : { ...finalState }

  if (enter.length) {
    if (enterMs <= 0 || elapsed <= 0) {
      state = keyframeState(firstEnter, amount)
    } else if (elapsed < enterMs) {
      const t = clamp01(elapsed / enterMs)
      state = sampleKeyframe(firstEnter, lastEnter, t, amount)
    } else {
      state = keyframeState(lastEnter, amount)
      // Position only animates during enter (exit uses opacity/scale/blur).
      state.dx = 0
      state.dy = 0
    }
  }

  if (exit.length && exitMs > 0) {
    const exitStart = Math.max(0, segmentMs - exitMs)
    if (elapsed > exitStart) {
      const t = clamp01((elapsed - exitStart) / exitMs)
      const exitState = sampleKeyframe(exit[0], exit[exit.length - 1], t, amount)
      state = {
        ...state,
        opacity: exitState.opacity,
        scale: exitState.scale,
        blur: exitState.blur,
      }
    }
  }

  return state
}
