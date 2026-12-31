import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Download,
  Play,
  Pause,
  RotateCcw,
  Eye,
  Film,
  Volume2,
  Layers,
  PencilLine,
  Loader2,
} from 'lucide-react'
import {
  CANVAS_H,
  CANVAS_W,
  MAX_X,
  MIN_X,
  captionConfig,
  captionGeometry,
  fontLineHeight,
  stripSpeechTags,
} from '../captions.js'
import { backgroundTransform } from '../backgroundEffects.js'
import {
  FALLBACK_CAPTION_ANIMATIONS,
  findCaptionAnimation,
  sampleCaptionAnimation,
} from '../captionAnimations.js'

const watermarkPositions = {
  top_left: { top: '3.2%', left: '4.4%' },
  top_right: { top: '3.2%', right: '4.4%' },
  bottom_left: { bottom: '3.2%', left: '4.4%' },
  bottom_right: { bottom: '3.2%', right: '4.4%' },
}

function fmt(sec) {
  const s = Math.max(0, Number(sec) || 0)
  const m = Math.floor(s / 60)
  const r = Math.floor(s % 60)
  return `${m}:${String(r).padStart(2, '0')}`
}

function pickLineAt(lines, t) {
  if (!lines.length) return 0
  let previous = 0
  for (let i = 0; i < lines.length; i++) {
    const start = Number(lines[i].start)
    const end = Number(lines[i].end)
    if (!Number.isFinite(start)) continue
    if (Number.isFinite(end) && t >= start && t < end) {
      return i
    }
    // In gaps between lines, keep the most recent line instead of jumping to the last.
    if (t >= start) previous = i
  }
  if (Number.isFinite(Number(lines[0].start)) && t < Number(lines[0].start)) return 0
  return previous
}

const OVERLAY_DIRECTIONS = {
  up: [0, -1],
  down: [0, 1],
  left: [-1, 0],
  right: [1, 0],
  diagonal_up: [1, -1],
  diagonal_down: [1, 1],
}

const OV_W = 360
const OV_H = 640
const OV_DUR = 6
const OV_COLORS = [
  [255, 226, 170],
  [255, 238, 205],
  [255, 210, 140],
  [255, 248, 230],
]

function mulberry32(seed) {
  let a = seed >>> 0
  return function rng() {
    a = (a + 0x6d2b79f5) >>> 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function buildOverlayParticles(params) {
  const count = Math.max(1, Math.min(300, Math.round(Number(params?.count) || 110)))
  const speed = Math.max(0.25, Math.min(3, Number(params?.speed) || 1))
  const size = Math.max(0.5, Math.min(2.5, Number(params?.size) || 1))
  const twinkleParam =
    params?.twinkle === undefined ? 1 : Math.max(0, Math.min(3, Number(params.twinkle) || 0))
  const [dirX, dirY] = OVERLAY_DIRECTIONS[params?.direction] || OVERLAY_DIRECTIONS.up
  const rng = mulberry32(7)
  const baseScreens = Math.max(1, Math.round(speed * 2))
  const scale = (OV_W / 1080) * size
  const bigCount = count >= 4 ? Math.max(1, Math.round(count * 0.1)) : 0
  const smallCount = count - bigCount
  const list = []
  for (let i = 0; i < count; i++) {
    const big = i >= smallCount
    const r = big
      ? (14 + rng() * 20) * scale
      : (2.5 + rng() * 6) * scale
    const a = big ? 0.12 + rng() * 0.18 : 0.3 + rng() * 0.6
    const screens = Math.max(1, Math.round(baseScreens * (0.7 + rng() * 0.7)))
    const vx = dirX * OV_W * screens
    const vy = dirY * OV_H * screens
    const horizontal = dirY === 0
    const sway = (horizontal ? 0.01 + rng() * 0.025 : 0.01 + rng() * 0.025) * (horizontal ? OV_H : OV_W)
    const twinkleActive = twinkleParam > 0.001
    const twCycles = twinkleActive
      ? Math.max(1, Math.round((1 + Math.floor(rng() * 3)) * twinkleParam))
      : 0
    const color = OV_COLORS[i % OV_COLORS.length]
    list.push({
      x: rng() * OV_W,
      y: rng() * OV_H,
      vx,
      vy,
      sway,
      horizontal,
      swayCycles: 1 + Math.floor(rng() * 2),
      swayPhase: rng() * Math.PI * 2,
      r,
      a,
      twCycles,
      twAmp: Math.min(1, twinkleParam),
      twPhase: rng() * Math.PI * 2,
      color,
    })
  }
  return list
}

function makeParticleSprite(r, color) {
  const canvas = document.createElement('canvas')
  const half = Math.max(4, Math.ceil(r * 2.2) + 2)
  const dim = half * 2
  canvas.width = dim
  canvas.height = dim
  const ctx = canvas.getContext('2d')
  const grad = ctx.createRadialGradient(half, half, 0, half, half, half)
  const rgb = color.join(',')
  grad.addColorStop(0, `rgba(${rgb},1)`)
  grad.addColorStop(0.3, `rgba(${rgb},0.55)`)
  grad.addColorStop(0.65, `rgba(${rgb},0.12)`)
  grad.addColorStop(1, `rgba(${rgb},0)`)
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, dim, dim)
  return canvas
}

function GeneratedParticles({ params, opacity = 0.35 }) {
  const canvasRef = useRef(null)
  const paramsKey = `${params?.count}|${params?.speed}|${params?.direction}|${params?.size}|${params?.twinkle}`
  const particles = useMemo(
    () => buildOverlayParticles(params),
    [paramsKey], // eslint-disable-line react-hooks/exhaustive-deps
  )
  const sprites = useMemo(
    () => particles.map((p) => makeParticleSprite(p.r, p.color)),
    [particles],
  )

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    let raf = 0
    const started = performance.now()
    const draw = (now) => {
      const t = (((now - started) / 1000) % OV_DUR) / OV_DUR
      ctx.clearRect(0, 0, OV_W, OV_H)
      ctx.globalCompositeOperation = 'lighter'
      for (let i = 0; i < particles.length; i++) {
        const p = particles[i]
        let cx = (p.x + p.vx * t) % OV_W
        let cy = (p.y + p.vy * t) % OV_H
        const sway =
          p.sway * Math.sin(Math.PI * 2 * p.swayCycles * t + p.swayPhase)
        if (p.horizontal) cy = (cy + sway) % OV_H
        else cx = (cx + sway) % OV_W
        if (cx < 0) cx += OV_W
        if (cy < 0) cy += OV_H
        let twinkle = 1
        if (p.twCycles) {
          twinkle =
            1 -
            p.twAmp *
              0.45 *
              (0.5 + 0.5 * Math.sin(Math.PI * 2 * p.twCycles * t + p.twPhase))
        }
        const alpha = p.a * twinkle
        if (alpha <= 0.01) continue
        const sprite = sprites[i]
        ctx.globalAlpha = Math.min(1, alpha)
        ctx.drawImage(
          sprite,
          cx - sprite.width / 2,
          cy - sprite.height / 2,
        )
      }
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [particles, sprites])

  return (
    <canvas
      ref={canvasRef}
      width={OV_W}
      height={OV_H}
      className="preview-overlay-video pointer-events-none absolute inset-0 z-[4] h-full w-full object-cover"
      style={{ opacity }}
    ></canvas>
  )
}

export default function PreviewCanvas({
  backgroundUrl = null,
  overlayUrl = null,
  overlaySource = 'asset',
  overlayParams = null,
  overlayOpacity = 0.35,
  overlayActive = false,
  backgroundEffect = 'slow_push',
  backgroundIntensity = 1.0,
  watermarkText = '',
  watermarkPosition = 'bottom_right',
  settings = {},
  captionAnimations = FALLBACK_CAPTION_ANIMATIONS,
  fonts = { bengali: [], urdu: [] },
  line = { bengali: '', urdu: '' },
  lines = [],
  activeIndex = 0,
  busy = null,
  onActiveIndexChange,
  audioUrl = null,
  audioDuration = 0,
  musicUrl = null,
  bgmVolume = 0.15,
  bgmFadeOutSec = 2.0,
  videoUrl = null,
  onCaptionChange,
  onCaptionSelect,
}) {
  const stageEl = useRef(null)
  const canvasEl = useRef(null)
  const audioEl = useRef(null)
  const musicEl = useRef(null)
  const rafId = useRef(null)
  const activeIndexRef = useRef(activeIndex)
  const linesRef = useRef(lines)
  const bgmVolumeRef = useRef(bgmVolume)
  const bgmFadeRef = useRef(bgmFadeOutSec)
  const durationRef = useRef(audioDuration)
  activeIndexRef.current = activeIndex
  linesRef.current = lines
  bgmVolumeRef.current = bgmVolume
  bgmFadeRef.current = bgmFadeOutSec

  const [canvasW, setCanvasW] = useState(300)
  const [viewMode, setViewMode] = useState(videoUrl ? 'video' : 'preview')
  const [isPlaying, setIsPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [mediaDuration, setMediaDuration] = useState(0)
  const [demoTime, setDemoTime] = useState(0)
  const [captionDemoMs, setCaptionDemoMs] = useState(0)
  const [centerGuides, setCenterGuides] = useState({ x: false, y: false })

  function measure() {
    const el = stageEl.current
    if (!el) return
    const cs = getComputedStyle(el)
    const padX =
      (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0)
    const padY =
      (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0)
    const maxH = Math.max(160, el.clientHeight - padY)
    const maxW = Math.max(120, el.clientWidth - padX)
    const w = Math.min(maxW, (maxH * 9) / 16)
    setCanvasW(Math.floor(w))
  }

  function stopRaf() {
    if (rafId.current) cancelAnimationFrame(rafId.current)
    rafId.current = null
  }

  function pauseMusic() {
    const el = musicEl.current
    if (el && !el.paused) el.pause()
  }

  function seekMusic(t) {
    const el = musicEl.current
    if (!el) return
    const total = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : 0
    try {
      el.currentTime = total ? Math.max(0, t) % total : 0
    } catch {
      el.currentTime = 0
    }
  }

  function applyMusicVolume(t) {
    const el = musicEl.current
    if (!el) return
    const base = Math.max(0, Number(bgmVolumeRef.current) || 0)
    const fade = Math.max(0, Number(bgmFadeRef.current) || 0)
    const total = Number(durationRef.current) || 0
    let gain = base
    if (total > 0 && fade > 0) {
      const remaining = total - t
      if (remaining < fade) gain = base * Math.max(0, remaining / Math.max(fade, 0.001))
    }
    // HTMLMediaElement volume is capped at 1.0, but the renderer allows up to 2.0
    el.volume = Math.min(1, gain)
  }

  function syncMusic(t) {
    const el = musicEl.current
    if (!el) return
    if (!el.paused) {
      const total = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : 0
      const target = total ? Math.max(0, t) % total : Math.max(0, t)
      // Keep the looped track locked to the voiceover timeline.
      if (Math.abs(el.currentTime - target) > 0.5) seekMusic(t)
      applyMusicVolume(t)
    }
  }

  function pauseAudio() {
    const el = audioEl.current
    if (el && !el.paused) el.pause()
    pauseMusic()
    setIsPlaying(false)
    stopRaf()
  }

  function tick() {
    const el = audioEl.current
    if (el && !el.paused) {
      const t = el.currentTime
      setCurrentTime(t)
      syncMusic(t)
      const idx = pickLineAt(linesRef.current, t)
      if (idx !== activeIndexRef.current) onActiveIndexChange?.(idx)
      rafId.current = requestAnimationFrame(tick)
    } else {
      stopRaf()
    }
  }

  async function togglePlay() {
    const el = audioEl.current
    if (!el) return
    if (el.paused) {
      try {
        const total = Number(durationRef.current) || 0
        if (el.ended || (total > 0 && el.currentTime >= total - 0.05)) {
          // Playing again from the end should restart the preview from the top.
          el.currentTime = 0
          setCurrentTime(0)
          if (linesRef.current.length) onActiveIndexChange?.(0)
        }
        seekMusic(el.currentTime)
        applyMusicVolume(el.currentTime)
        await Promise.allSettled([el.play(), musicEl.current?.play()])
        if (el.paused) throw new Error('Voiceover did not start')
        setIsPlaying(true)
        stopRaf()
        rafId.current = requestAnimationFrame(tick)
      } catch {
        pauseMusic()
        setIsPlaying(false)
      }
    } else {
      pauseAudio()
    }
  }

  function onAudioEnded() {
    pauseMusic()
    setIsPlaying(false)
    setCurrentTime(0)
    stopRaf()
    if (linesRef.current.length) onActiveIndexChange?.(0)
  }

  function onLoadedMetadata() {
    const el = audioEl.current
    if (el && Number.isFinite(el.duration)) setMediaDuration(el.duration)
  }

  function onScrub(event) {
    const el = audioEl.current
    if (!el) return
    const t = Number(event.target.value)
    el.currentTime = t
    seekMusic(t)
    applyMusicVolume(t)
    setCurrentTime(t)
    const idx = pickLineAt(lines, t)
    if (idx !== activeIndex) onActiveIndexChange?.(idx)
  }

  function restartAudio() {
    const el = audioEl.current
    if (!el) return
    el.currentTime = 0
    const m = musicEl.current
    if (m) {
      m.currentTime = 0
      applyMusicVolume(0)
    }
    setCurrentTime(0)
    if (idxSafe(0) !== activeIndex) onActiveIndexChange?.(0)
    if (el.paused) togglePlay()
  }

  function idxSafe(i) {
    return Math.min(Math.max(0, i), Math.max(0, lines.length - 1))
  }

  function startCaptionDrag(lang, event) {
    if (event.button !== undefined && event.button !== 0) return
    const canvas = canvasEl.current
    if (!canvas || !onCaptionChange) return
    event.preventDefault()
    event.stopPropagation()
    onCaptionSelect?.(lang)
    const rect = canvas.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    const geo = captionGeometry(captionConfig(settings, lang))
    const startX = event.clientX
    const startY = event.clientY
    const round = (v) => Math.round(v * 10000) / 10000
    const centerX = CANVAS_W / 2
    const centerY = CANVAS_H / 2
    // Snap tolerance stays constant on screen regardless of preview size.
    const snapX = (10 / rect.width) * CANVAS_W
    const snapY = (10 / rect.height) * CANVAS_H

    function onMove(ev) {
      let nextX = geo.x + ((ev.clientX - startX) / rect.width) * CANVAS_W
      let nextY = geo.y + ((ev.clientY - startY) / rect.height) * CANVAS_H
      // Hold Shift to constrain the caption to a straight horizontal or
      // vertical line (whichever axis the pointer has moved furthest along).
      if (ev.shiftKey) {
        const deltaX = Math.abs(ev.clientX - startX)
        const deltaY = Math.abs(ev.clientY - startY)
        if (deltaX >= deltaY) nextY = geo.y
        else nextX = geo.x
      }
      let clampedX = Math.min(Math.max(nextX, MIN_X), MAX_X)
      let clampedY = Math.min(Math.max(nextY, 0), CANVAS_H)
      let guideX = false
      let guideY = false
      if (Math.abs(clampedX - centerX) <= snapX) {
        clampedX = centerX
        guideX = true
      }
      if (Math.abs(clampedY - centerY) <= snapY) {
        clampedY = centerY
        guideY = true
      }
      setCenterGuides((prev) =>
        prev.x === guideX && prev.y === guideY ? prev : { x: guideX, y: guideY },
      )
      onCaptionChange(lang, {
        x: round(clampedX / CANVAS_W),
        y: round(clampedY / CANVAS_H),
      })
    }
    function onUp() {
      setCenterGuides({ x: false, y: false })
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
  }

  useEffect(() => {
    measure()
    const observer = new ResizeObserver(measure)
    if (stageEl.current) observer.observe(stageEl.current)
    window.addEventListener('resize', measure)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', measure)
      stopRaf()
    }
  }, [])

  useEffect(() => {
    setViewMode(videoUrl ? 'video' : 'preview')
    if (videoUrl) {
      const el = audioEl.current
      if (el && !el.paused) el.pause()
      pauseMusic()
      setIsPlaying(false)
      stopRaf()
    }
  }, [videoUrl])

  useEffect(() => {
    const el = audioEl.current
    if (el && !el.paused) el.pause()
    const m = musicEl.current
    if (m && !m.paused) m.pause()
    setIsPlaying(false)
    stopRaf()
    setCurrentTime(0)
    setMediaDuration(0)
  }, [audioUrl])

  useEffect(() => {
    const m = musicEl.current
    if (!m) return
    if (!m.paused) m.pause()
    m.currentTime = 0
    applyMusicVolume(0)
    // If a track is picked mid-playback, bring it in at the voiceover position.
    const voice = audioEl.current
    if (voice && !voice.paused) {
      seekMusic(voice.currentTime)
      applyMusicVolume(voice.currentTime)
      m.play().catch(() => {})
    }
  }, [musicUrl])

  // Before voiceover exists, run a short looping demo clock so the selected
  // background motion is visible while the user is still setting up assets.
  const backgroundEffectActive =
    viewMode === 'preview' &&
    !!backgroundUrl &&
    !!backgroundEffect &&
    backgroundEffect !== 'off'
  const showMotionDemo = !audioUrl && backgroundEffectActive

  useEffect(() => {
    if (!showMotionDemo) {
      setDemoTime(0)
      return undefined
    }
    let raf = 0
    let lastPaint = 0
    const started = performance.now()
    const loop = (now) => {
      if (now - lastPaint >= 33) {
        setDemoTime(((now - started) / 1000) % 12)
        lastPaint = now
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [showMotionDemo])

  useEffect(() => {
    applyMusicVolume(currentTime)
  }, [bgmVolume, bgmFadeOutSec])

  // Without a voiceover, loop the active caption's animation so its timing and
  // motion are visible in the live preview.
  useEffect(() => {
    if (audioUrl || !lines.length) {
      setCaptionDemoMs(0)
      return undefined
    }
    const start = Number(line?.start)
    const end = Number(line?.end)
    const segMs =
      Number.isFinite(start) && Number.isFinite(end) && end > start
        ? (end - start) * 1000
        : 2200
    const cycle = Math.max(1600, segMs + 600)
    let raf = 0
    let lastPaint = 0
    const started = performance.now()
    const loop = (now) => {
      if (now - lastPaint >= 33) {
        setCaptionDemoMs((now - started) % cycle)
        lastPaint = now
      }
      raf = requestAnimationFrame(loop)
    }
    setCaptionDemoMs(0)
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [audioUrl, activeIndex, line?.start, line?.end, lines.length])

  const canvasH = Math.round((canvasW * 16) / 9)

  const watermarkStyle = useMemo(
    () => watermarkPositions[watermarkPosition] || watermarkPositions.bottom_right,
    [watermarkPosition],
  )

  const displayBengali = stripSpeechTags(line?.bengali)
  const displayUrdu = stripSpeechTags(line?.urdu)
  const hasLine = !!(displayBengali || displayUrdu)
  const lineCount = lines.length
  const canvasScale = canvasW / CANVAS_W

  const downloadHref = videoUrl
    ? videoUrl + (videoUrl.includes('?') ? '&' : '?') + 'download=1'
    : '#'

  const segStartSec = Number(line?.start)
  const segEndSec = Number(line?.end)
  const hasLineTiming =
    Number.isFinite(segStartSec) &&
    Number.isFinite(segEndSec) &&
    segEndSec > segStartSec
  const lineSegmentMs = hasLineTiming
    ? Math.max(1, (segEndSec - segStartSec) * 1000)
    : 2200
  const usesAudioClock = !!audioUrl && hasLineTiming

  const captionLayers = [
    { lang: 'bengali', text: displayBengali },
    { lang: 'urdu', text: displayUrdu },
  ]
    .map(({ lang, text }) => {
      const cfg = captionConfig(settings, lang)
      const animPreset = findCaptionAnimation(captionAnimations, cfg.anim_preset)
      const demoOver = !usesAudioClock && captionDemoMs > lineSegmentMs
      const elapsedMs = usesAudioClock
        ? Math.max(0, currentTime * 1000 - segStartSec * 1000)
        : Math.min(captionDemoMs, lineSegmentMs)
      const anim = sampleCaptionAnimation(animPreset, {
        elapsedMs,
        segmentMs: lineSegmentMs,
        durationMs: cfg.fade_ms,
        intensity: cfg.anim_intensity,
        exitEnabled: cfg.anim_exit,
      })
      if (demoOver) anim.opacity = 0
      return { lang, text, cfg, geo: captionGeometry(cfg), anim }
    })
    .filter(({ text, cfg }) => cfg.show && text.trim())

  const duration = audioDuration || mediaDuration || 0
  durationRef.current = duration

  const progressPct = duration
    ? Math.min(100, Math.max(0, (currentTime / duration) * 100))
    : 0

  const effectTime = audioUrl ? currentTime : demoTime
  const effectDuration = audioUrl ? Math.max(duration || 12, 1) : 12
  const backgroundStyle = backgroundEffectActive
    ? {
        transform: backgroundTransform(
          backgroundEffect,
          backgroundIntensity,
          effectTime,
          effectDuration,
        ),
        transformOrigin: 'center center',
        willChange: 'transform',
      }
    : undefined

  return (
    <section className="preview-pane">
      {/* Panel header */}
      <div className="panel-head">
        <div className="preview-head-left">
          <span className="head-title">
            <Film className="h-3.5 w-3.5 shrink-0" />
            {viewMode === 'video' && videoUrl ? 'Rendered Output' : 'Live Preview'}
          </span>
          <span
            className="chip"
            title="Vertical 1080 × 1920 canvas"
          >
            9:16 · 1080p
          </span>
        </div>
        {lines.length ? (
          <span className="line-now">
            <PencilLine className="h-3.5 w-3.5 shrink-0" />
            <span>
              Line <strong>{activeIndex + 1}</strong> / {lineCount}
            </span>
          </span>
        ) : (
          <span className="line-now">No lines yet</span>
        )}
      </div>

      {/* Stage */}
      <div className="flex min-h-0 flex-1 flex-col">
        <div
          ref={stageEl}
          className="stage relative"
        >
          {/* Loading state over the always-visible preview */}
          {busy && (
            <div className="preview-loading absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 px-6 text-center">
              <Loader2 className="h-7 w-7 animate-spin text-accent-text" />
              <p className="text-[12.5px] font-bold text-fg">
                {busy === 'script'
                  ? 'Writing your script…'
                  : busy === 'audio'
                    ? 'Synthesizing voiceover…'
                    : 'Rendering video…'}
              </p>
              <p className="max-w-[260px] text-[11.5px] leading-relaxed text-fg-2">
                {busy === 'script'
                  ? 'The script will appear in the editor on the right. If the model is busy, it retries automatically.'
                  : busy === 'audio'
                    ? 'Generating audio and syncing each line’s timestamps.'
                    : 'FFmpeg is baking captions, music, overlay and watermark.'}
              </p>
            </div>
          )}

          {/* Rendered video player */}
          {viewMode === 'video' && videoUrl ? (
            <div
              className="preview-canvas relative z-10 shrink-0 overflow-hidden"
              style={{ width: canvasW + 'px', height: canvasH + 'px' }}
            >
              <video
                key={videoUrl}
                src={videoUrl}
                className="h-full w-full object-contain"
                controls
                playsInline
                preload="metadata"
              ></video>
            </div>
          ) : (
            /* Live 9:16 mockup */
            <div
              ref={canvasEl}
              className="preview-canvas relative z-10 shrink-0 overflow-hidden"
              style={{
                width: canvasW + 'px',
                height: canvasH + 'px',
              }}
            >
              {/* Background layer */}
              {backgroundUrl ? (
                <img
                  src={backgroundUrl}
                  alt="Background preview"
                  className="preview-background absolute inset-0 h-full w-full object-cover"
                  style={backgroundStyle}
                />
              ) : (
                <div className="preview-fallback-bg absolute inset-0"></div>
              )}

              {/* Vignette + darkening for legibility */}
              <div className="preview-vignette pointer-events-none absolute inset-0"></div>
              <div className="preview-grain pointer-events-none absolute inset-0"></div>

              {/* Particle overlay: generated canvas or selected video, screen-blended like the render */}
              {overlaySource === 'generated' ? (
                <GeneratedParticles
                  params={overlayParams}
                  opacity={overlayOpacity}
                />
              ) : overlayUrl ? (
                <video
                  key={overlayUrl}
                  src={overlayUrl}
                  className="preview-overlay-video pointer-events-none absolute inset-0 z-[4] h-full w-full object-cover"
                  style={{ opacity: overlayOpacity }}
                  autoPlay
                  loop
                  muted
                  playsInline
                  preload="auto"
                ></video>
              ) : overlayActive ? (
                <div
                  className="preview-overlay-fallback pointer-events-none absolute inset-0 z-[4]"
                  style={{ opacity: overlayOpacity }}
                ></div>
              ) : null}

              {/* Watermark */}
              {watermarkText && watermarkText.trim() && (
                <div
                  className="preview-watermark pointer-events-none absolute select-none whitespace-nowrap"
                  style={{
                    ...watermarkStyle,
                    fontFamily: "'DejaVu Sans', sans-serif",
                    fontSize: `${32 * canvasScale}px`,
                    opacity: 0.45,
                  }}
                >
                  {watermarkText}
                </div>
              )}

              {/* Captions — independently positioned on the 1080x1920 canvas */}
              {!hasLine && (
                <div className="preview-empty-copy pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-2 px-[8%] text-center opacity-45">
                  <PencilLine className="h-5 w-5" />
                  <p className="text-[11px] font-medium leading-relaxed">
                    Subtitle preview
                  </p>
                  <p className="max-w-[80%] text-[10px] leading-relaxed opacity-80">
                    Generate a script or add a line on the right to see it styled here.
                  </p>
                </div>
              )}

              {captionLayers.map(({ lang, text, cfg, geo, anim }) => {
                const isUrdu = lang === 'urdu'
                const outline = Math.max(0, cfg.outline_width)
                const shadow = Math.max(0, cfg.shadow)
                const fallback = isUrdu
                  ? "'Noto Naskh Arabic', serif"
                  : "'Noto Sans Bengali', serif"
                const filters = []
                if (shadow > 0) {
                  filters.push(
                    `drop-shadow(${shadow * canvasScale}px ${shadow * canvasScale}px 0 var(--preview-caption-shadow))`,
                  )
                }
                if (anim.blur > 0.01) {
                  filters.push(`blur(${anim.blur * canvasScale}px)`)
                }
                return (
                  <div
                    key={`caption-${lang}`}
                    className="absolute z-[5] select-none"
                    title={`Drag ${isUrdu ? 'Urdu' : 'Bangla'} caption to move`}
                    onPointerDown={(e) => startCaptionDrag(lang, e)}
                    style={{
                      left: `${(geo.x / CANVAS_W) * 100}%`,
                      top: `${(geo.y / CANVAS_H) * 100}%`,
                      width: `${((geo.halfWidth * 2) / CANVAS_W) * 100}%`,
                      transform: 'translate(-50%, -50%)',
                      opacity: Math.min(1, Math.max(0, cfg.opacity)),
                      cursor: 'grab',
                      touchAction: 'none',
                    }}
                  >
                    <div
                      key={`caption-line-${lang}-${activeIndex}`}
                      className="w-full"
                      lang={isUrdu ? 'ur' : 'bn'}
                      dir={isUrdu ? 'rtl' : 'ltr'}
                      style={{
                        opacity: anim.opacity,
                        transform: `translate(${anim.dx * canvasScale}px, ${
                          anim.dy * canvasScale
                        }px) scale(${anim.scale})`,
                        transformOrigin: 'center center',
                        fontFamily: `'${cfg.font}', ${fallback}`,
                        fontSize: `${Math.max(1, cfg.size) * canvasScale}px`,
                        lineHeight: fontLineHeight(cfg.font, fonts),
                        fontWeight: isUrdu ? 400 : 700,
                        color: cfg.color,
                        textAlign: 'center',
                        whiteSpace: 'pre-wrap',
                        overflowWrap: 'break-word',
                        paintOrder: 'stroke fill',
                        WebkitTextStroke:
                          outline > 0
                            ? `${outline * 2 * canvasScale}px ${cfg.outline_color}`
                            : undefined,
                        filter: filters.length ? filters.join(' ') : undefined,
                      }}
                    >
                      {text}
                    </div>
                  </div>
                )
              })}

              {/* Lime centre guides while a caption snaps to the X or Y axis */}
              {centerGuides.x && (
                <div
                  className="caption-center-guide caption-center-guide-v"
                  aria-hidden="true"
                ></div>
              )}
              {centerGuides.y && (
                <div
                  className="caption-center-guide caption-center-guide-h"
                  aria-hidden="true"
                ></div>
              )}
            </div>
          )}
        </div>

        {/* Controls under stage */}
        <div className="transport-wrap">
          {/* Rendered output actions */}
          {viewMode === 'video' && videoUrl ? (
            <div className="mx-auto flex max-w-[420px] items-center gap-2">
              <a href={downloadHref} className="btn btn-primary flex-1" download>
                <Download className="h-4 w-4" />
                Download MP4
              </a>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setViewMode('preview')}
              >
                <Eye className="h-4 w-4" />
                Live preview
              </button>
            </div>
          ) : (
            /* Audio scrubber + back-to-video */
            <div className="mx-auto max-w-[420px] space-y-2">
              {audioUrl ? (
                <div className="transport">
                  <audio
                    ref={audioEl}
                    src={audioUrl}
                    preload="metadata"
                    onLoadedMetadata={onLoadedMetadata}
                    onEnded={onAudioEnded}
                  ></audio>
                  {musicUrl && (
                    <audio
                      ref={musicEl}
                      src={musicUrl}
                      loop
                      preload="auto"
                      aria-hidden="true"
                    ></audio>
                  )}
                  <button
                    type="button"
                    className="play-btn"
                    title={isPlaying ? 'Pause voiceover' : 'Play voiceover'}
                    aria-label={isPlaying ? 'Pause voiceover' : 'Play voiceover'}
                    onClick={togglePlay}
                  >
                    {isPlaying ? (
                      <Pause className="h-3.5 w-3.5" />
                    ) : (
                      <Play className="h-3.5 w-3.5 translate-x-[1px]" fill="currentColor" />
                    )}
                  </button>
                  <button
                    type="button"
                    className="icon-btn"
                    title="Restart voiceover preview"
                    onClick={restartAudio}
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                  </button>
                  <div className="min-w-0 flex-1">
                    <input
                      type="range"
                      min="0"
                      max={duration || 1}
                      step="0.01"
                      value={currentTime}
                      className="range"
                      style={{ '--fill': `${progressPct}%` }}
                      aria-label="Voiceover position"
                      onChange={onScrub}
                    />
                  </div>
                  <span className="transport-time">
                    {fmt(currentTime)} / {fmt(duration)}
                  </span>
                </div>
              ) : (
                <div className="empty-transport">
                  <Volume2 className="h-3.5 w-3.5 shrink-0" />
                  Generate audio to preview the voiceover with synced lines
                </div>
              )}

              {videoUrl && (
                <button
                  type="button"
                  className="btn btn-secondary w-full"
                  onClick={() => setViewMode('video')}
                >
                  <Layers className="h-4 w-4" />
                  Back to rendered video
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
