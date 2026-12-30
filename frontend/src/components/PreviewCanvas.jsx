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

// Deterministic floating particles for the live overlay hint
const particles = Array.from({ length: 18 }, (_, i) => ({
  left: `${(i * 37 + 11) % 96}%`,
  top: `${(i * 53 + 7) % 94}%`,
  size: `${2 + ((i * 7) % 4)}px`,
  delay: `${(i % 9) * 0.7}s`,
  duration: `${7 + (i % 6)}s`,
}))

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
  for (let i = 0; i < lines.length; i++) {
    const start = Number(lines[i].start)
    const end = Number(lines[i].end)
    if (Number.isFinite(start) && Number.isFinite(end) && t >= start && t < end) {
      return i
    }
  }
  if (Number.isFinite(Number(lines[0].start)) && t < Number(lines[0].start)) return 0
  return lines.length - 1
}

export default function PreviewCanvas({
  backgroundUrl = null,
  overlayActive = false,
  watermarkText = '',
  watermarkPosition = 'bottom_right',
  settings = {},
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

    function onMove(ev) {
      const nextX = geo.x + ((ev.clientX - startX) / rect.width) * CANVAS_W
      const nextY = geo.y + ((ev.clientY - startY) / rect.height) * CANVAS_H
      const clampedX = Math.min(Math.max(nextX, MIN_X), MAX_X)
      const clampedY = Math.min(Math.max(nextY, 0), CANVAS_H)
      onCaptionChange(lang, {
        x: round(clampedX / CANVAS_W),
        y: round(clampedY / CANVAS_H),
      })
    }
    function onUp() {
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

  useEffect(() => {
    applyMusicVolume(currentTime)
  }, [bgmVolume, bgmFadeOutSec])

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

  const captionLayers = [
    { lang: 'bengali', text: displayBengali },
    { lang: 'urdu', text: displayUrdu },
  ]
    .map(({ lang, text }) => {
      const cfg = captionConfig(settings, lang)
      return { lang, text, cfg, geo: captionGeometry(cfg) }
    })
    .filter(({ text, cfg }) => cfg.show && text.trim())

  const duration = audioDuration || mediaDuration || 0
  durationRef.current = duration

  const progressPct = duration
    ? Math.min(100, Math.max(0, (currentTime / duration) * 100))
    : 0

  return (
    <section className="flex h-full min-h-0 flex-col bg-ink">
      {/* Panel header */}
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-line px-4">
        <div className="flex items-center gap-2">
          <Film className="w-3.5 h-3.5 text-gold" />
          <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-slate-400">
            {viewMode === 'video' && videoUrl ? 'Rendered Output' : 'Live Preview'}
          </span>
          <span
            className="chip border border-line bg-panel-2 text-slate-400"
            title="Vertical 1080 × 1920 canvas"
          >
            9:16 · 1080p
          </span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-slate-500">
          {lines.length ? (
            <>
              <PencilLine className="w-3 h-3" />
              <span>
                Line <span className="font-semibold text-gold">{activeIndex + 1}</span> /{' '}
                {lineCount}
              </span>
            </>
          ) : (
            <span className="text-slate-600">No lines yet</span>
          )}
        </div>
      </div>

      {/* Stage */}
      <div className="flex min-h-0 flex-1 flex-col">
        <div
          ref={stageEl}
          className="relative flex min-h-0 flex-1 items-center justify-center px-4 py-4"
        >
          {/* subtle stage glow */}
          <div
            className="pointer-events-none absolute inset-0 opacity-70"
            style={{
              background:
                'radial-gradient(ellipse 55% 45% at 50% 42%, rgba(232, 176, 106, 0.07), transparent 70%)',
            }}
          ></div>

          {/* Loading state over the always-visible preview */}
          {busy && (
            <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 bg-ink/80 px-6 text-center backdrop-blur-sm">
              <Loader2 className="h-7 w-7 animate-spin text-gold" />
              <p className="text-[12.5px] font-bold text-slate-200">
                {busy === 'script'
                  ? 'Writing your poem…'
                  : busy === 'audio'
                    ? 'Synthesizing voiceover…'
                    : 'Rendering video…'}
              </p>
              <p className="max-w-[260px] text-[11px] leading-relaxed text-slate-400">
                {busy === 'script'
                  ? 'The script will appear in the editor on the right.'
                  : busy === 'audio'
                    ? 'Generating audio and syncing each line’s timestamps.'
                    : 'FFmpeg is baking captions, music, overlay and watermark.'}
              </p>
            </div>
          )}

          {/* Rendered video player */}
          {viewMode === 'video' && videoUrl ? (
            <div
              className="relative z-10 shrink-0 overflow-hidden rounded-2xl border border-line bg-black shadow-[0_30px_80px_-20px_rgba(0,0,0,0.9)]"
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
              className="relative z-10 shrink-0 overflow-hidden rounded-2xl border border-line bg-[#0f1219] shadow-[0_30px_80px_-20px_rgba(0,0,0,0.9)] ring-1 ring-white/5"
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
                  className="animate-kenburns absolute inset-0 h-full w-full object-cover"
                />
              ) : (
                <div
                  className="absolute inset-0"
                  style={{
                    background:
                      'radial-gradient(ellipse 90% 60% at 50% 18%, #28324a 0%, transparent 60%), radial-gradient(ellipse 70% 50% at 20% 90%, #2c2030 0%, transparent 60%), linear-gradient(160deg, #101624 0%, #090b12 55%, #0d0a10 100%)',
                  }}
                ></div>
              )}

              {/* Vignette + darkening for legibility */}
              <div
                className="pointer-events-none absolute inset-0"
                style={{
                  background:
                    'radial-gradient(ellipse 85% 75% at 50% 50%, transparent 35%, rgba(0, 0, 0, 0.55) 100%), linear-gradient(180deg, rgba(0, 0, 0, 0.25) 0%, transparent 25%, transparent 70%, rgba(0, 0, 0, 0.35) 100%)',
                }}
              ></div>
              <div className="preview-grain pointer-events-none absolute inset-0"></div>

              {/* Overlay shimmer hint */}
              {overlayActive && (
                <div className="pointer-events-none absolute inset-0">
                  {particles.map((p, i) => (
                    <span
                      key={i}
                      className="overlay-particle absolute rounded-full bg-amber-100"
                      style={{
                        left: p.left,
                        top: p.top,
                        width: p.size,
                        height: p.size,
                        animationDelay: p.delay,
                        animationDuration: p.duration,
                      }}
                    ></span>
                  ))}
                </div>
              )}

              {/* Watermark */}
              {watermarkText && watermarkText.trim() && (
                <div
                  className="pointer-events-none absolute select-none whitespace-nowrap text-white"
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
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-2 px-[8%] text-center opacity-45">
                  <PencilLine className="w-5 h-5 text-slate-300" />
                  <p className="text-[11px] font-medium leading-relaxed text-slate-300">
                    Subtitle preview
                  </p>
                  <p className="max-w-[80%] text-[10px] leading-relaxed text-slate-400">
                    Generate a script or add a line on the right to see it styled here.
                  </p>
                </div>
              )}

              {captionLayers.map(({ lang, text, cfg, geo }) => {
                const isUrdu = lang === 'urdu'
                const outline = Math.max(0, cfg.outline_width)
                const shadow = Math.max(0, cfg.shadow)
                const fallback = isUrdu
                  ? "'Noto Naskh Arabic', serif"
                  : "'Noto Sans Bengali', serif"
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
                      className="caption-fade w-full"
                      lang={isUrdu ? 'ur' : 'bn'}
                      dir={isUrdu ? 'rtl' : 'ltr'}
                      style={{
                        '--fade-ms': `${Math.max(0, cfg.fade_ms)}ms`,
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
                        filter:
                          shadow > 0
                            ? `drop-shadow(${shadow * canvasScale}px ${shadow * canvasScale}px 0 rgba(0,0,0,0.5))`
                            : undefined,
                      }}
                    >
                      {text}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Controls under stage */}
        <div className="shrink-0 px-4 pb-4">
          {/* Rendered output actions */}
          {viewMode === 'video' && videoUrl ? (
            <div className="mx-auto flex max-w-[420px] items-center gap-2">
              <a href={downloadHref} className="btn btn-primary flex-1" download>
                <Download className="w-4 h-4" />
                Download MP4
              </a>
              <button className="btn btn-secondary" onClick={() => setViewMode('preview')}>
                <Eye className="w-4 h-4" />
                Live preview
              </button>
            </div>
          ) : (
            /* Audio scrubber + back-to-video */
            <div className="mx-auto max-w-[420px] space-y-2">
              {audioUrl ? (
                <div className="flex items-center gap-2.5 rounded-xl border border-line bg-panel px-3 py-2">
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
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gold text-ink transition hover:bg-gold-soft"
                    title={isPlaying ? 'Pause voiceover' : 'Play voiceover'}
                    onClick={togglePlay}
                  >
                    {isPlaying ? (
                      <Pause className="w-3.5 h-3.5" />
                    ) : (
                      <Play className="w-3.5 h-3.5 translate-x-[1px]" fill="currentColor" />
                    )}
                  </button>
                  <button
                    className="icon-btn"
                    title="Restart voiceover preview"
                    onClick={restartAudio}
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                  </button>
                  <div className="relative flex-1">
                    <input
                      type="range"
                      min="0"
                      max={duration || 1}
                      step="0.01"
                      value={currentTime}
                      className="range"
                      style={{
                        background: `linear-gradient(to right, #e8b06a 0%, #e8b06a ${progressPct}%, #232833 ${progressPct}%, #232833 100%)`,
                      }}
                      aria-label="Voiceover position"
                      onChange={onScrub}
                    />
                  </div>
                  <span className="shrink-0 font-mono text-[10.5px] text-slate-400">
                    {fmt(currentTime)} / {fmt(duration)}
                  </span>
                </div>
              ) : (
                <div className="flex items-center justify-center gap-2 rounded-xl border border-dashed border-line/80 bg-panel/40 px-3 py-2.5 text-[11px] text-slate-500">
                  <Volume2 className="w-3.5 h-3.5" />
                  Generate audio to preview the voiceover with synced lines
                </div>
              )}

              {videoUrl && (
                <button
                  className="btn btn-secondary w-full"
                  onClick={() => setViewMode('video')}
                >
                  <Layers className="w-4 h-4" />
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
