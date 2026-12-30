import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Clapperboard,
  History,
  ChevronDown,
  RefreshCw,
  Check,
  Loader2,
  Film,
  TerminalSquare,
  ChevronUp,
  CircleAlert,
  CircleCheck,
  Info,
  FolderOpen,
  Clock3,
  Mic2,
  Sparkles,
  ArrowRight,
  X,
  AlertTriangle,
  Type,
} from 'lucide-react'
import SidebarControls from './components/SidebarControls.jsx'
import PreviewCanvas from './components/PreviewCanvas.jsx'
import ScriptEditor from './components/ScriptEditor.jsx'
import { CAPTION_DEFAULTS } from './captions.js'

// ---------------------------------------------------------------------------
// Helpers: API, logging, timings
// ---------------------------------------------------------------------------

async function api(path, options = {}) {
  const res = await fetch(path, options)
  let data = null
  try {
    data = await res.json()
  } catch {
    data = null
  }
  if (!res.ok) {
    const detail = data?.detail
    let message = `Request failed (HTTP ${res.status})`
    if (typeof detail === 'string') message = detail
    else if (Array.isArray(detail)) {
      message = detail
        .map((d) => `${(d.loc || []).slice(-1)[0] || 'field'}: ${d.msg || 'invalid'}`)
        .join('; ')
    } else if (detail) message = JSON.stringify(detail)
    throw new Error(message)
  }
  return data
}

function postJson(path, body) {
  return api(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

function estimateTimings(rawLines, totalSeconds = null) {
  const list = rawLines.map((l) => ({
    bengali: (l.bengali || '').trim(),
    urdu: (l.urdu || '').trim(),
    style: (l.style || '').trim(),
  }))
  if (!list.length) return []
  const weights = list.map((l) => Math.max((l.bengali || '').length, 1))
  const total = totalSeconds || Math.max(2.2 * list.length, 8)
  let cursor = 0
  const sum = weights.reduce((a, b) => a + b, 0)
  return list.map((line, i) => {
    const dur = (total * weights[i]) / sum
    const start = Math.round(cursor * 10) / 10
    const end = Math.round((cursor + dur) * 10) / 10
    cursor += dur
    return { ...line, start, end: Math.max(end, start + 0.5) }
  })
}

function assetUrl(kind, name) {
  if (!name) return null
  const folder = { background: 'backgrounds', music: 'bg_music', overlay: 'overlays' }[kind]
  return `/assets/${folder}/${encodeURIComponent(name)}`
}

function shortRunId(id) {
  if (!id) return ''
  const parts = String(id).split('_')
  if (parts.length >= 4) {
    const date = parts[0]
    const time = parts[1]
    return `${date.slice(4, 6)}/${date.slice(6, 8)} ${time.slice(0, 2)}:${time.slice(2, 4)} · ${parts[parts.length - 1]}`
  }
  return id
}

function runTimeLabel(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

const initialSettings = {
  provider: 'auto',
  tts_engine: 'edge-tts',
  tts_model: 'gemini-3.8-flash-tts',
  voice: '',
  voice_volume: 1.0,
  bgm_volume: 0.15,
  bgm_fade_out_sec: 2.0,
  watermark_text: '@plusemon',
  watermark_position: 'bottom_right',
  ...Object.fromEntries(
    ['bengali', 'urdu'].flatMap((lang) =>
      Object.entries(CAPTION_DEFAULTS[lang]).map(([key, value]) => [`${lang}_${key}`, value]),
    ),
  ),
}

function normalizeSettings(saved) {
  const source = saved && typeof saved === 'object' ? saved : {}
  const next = { ...initialSettings }
  for (const key of Object.keys(initialSettings)) {
    if (source[key] !== undefined && source[key] !== null) next[key] = source[key]
  }
  // Migrate legacy flat caption settings from older run.json files.
  if (source.urdu_font === undefined && source.secondary_font) {
    next.urdu_font = source.secondary_font
  }
  if (source.bengali_fade_ms === undefined && source.subtitle_fade_ms != null) {
    next.bengali_fade_ms = source.subtitle_fade_ms
  }
  if (source.urdu_fade_ms === undefined && source.subtitle_fade_ms != null) {
    next.urdu_fade_ms = source.subtitle_fade_ms
  }
  return next
}

function reconcileFonts(settings, fonts) {
  let next = settings
  for (const lang of ['bengali', 'urdu']) {
    const list = fonts?.[lang] || []
    const key = `${lang}_font`
    if (list.length && !list.some((font) => font.name === settings[key])) {
      next = { ...next, [key]: list[0].name }
    }
  }
  return next
}

export default function App() {
  // ---------------------------------------------------------------------------
  // State
  // ---------------------------------------------------------------------------

  const [topic, setTopic] = useState('')
  const [scriptTitle, setScriptTitle] = useState('')
  const [runId, setRunId] = useState(null)
  const [lines, setLines] = useState([])
  const [activeIndex, setActiveIndex] = useState(0)

  const [settings, setSettings] = useState(initialSettings)
  const [fonts, setFonts] = useState({ bengali: [], urdu: [] })
  const [captionTab, setCaptionTab] = useState('bengali')
  const [assets, setAssets] = useState({ background: [], music: [], overlay: [] })
  const [selected, setSelected] = useState({ background: null, music: null, overlay: null })

  const [audioUrl, setAudioUrl] = useState(null)
  const [videoUrl, setVideoUrl] = useState(null)
  const [audioDuration, setAudioDuration] = useState(0)

  const [busy, setBusy] = useState(null) // null | 'script' | 'audio' | 'render'
  const [uploading, setUploading] = useState(null)
  const [health, setHealth] = useState(null)

  const [runs, setRuns] = useState([])
  const [historyOpen, setHistoryOpen] = useState(false)
  const [logsOpen, setLogsOpen] = useState(false)
  const [logs, setLogs] = useState([])

  const [activeStep, setActiveStep] = useState('script')
  const [openSection, setOpenSection] = useState('concept')
  const [errorBanner, setErrorBanner] = useState(null)
  const [audioStale, setAudioStale] = useState(false)
  const [renderStale, setRenderStale] = useState(false)

  const logSeq = useRef(0)
  const historyEl = useRef(null)
  const logEl = useRef(null)

  // ---------------------------------------------------------------------------
  // Logging
  // ---------------------------------------------------------------------------

  function pushLog(message, level = 'info') {
    const now = new Date()
    const t = now.toLocaleTimeString([], {
      hour12: false,
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
    setLogs((prev) => {
      const next = [...prev, { id: ++logSeq.current, t, message, level }]
      return next.length > 250 ? next.slice(next.length - 250) : next
    })
    if (level === 'error') {
      setErrorBanner({ message, id: Date.now() })
    }
  }

  // Edits invalidate generated outputs. Audio goes stale when the script or the
  // voice settings change; the render goes stale on any visual/settings change.
  function markAudioEdited() {
    if (audioUrl) setAudioStale(true)
  }
  function markRenderEdited() {
    if (videoUrl) setRenderStale(true)
  }
  function changeSetting(key, value) {
    setSettings((prev) => ({ ...prev, [key]: value }))
    if (['tts_engine', 'tts_model', 'voice', 'voice_volume'].includes(key)) {
      markAudioEdited()
    }
    markRenderEdited()
  }
  function changeLines(next) {
    setLines(next)
    markAudioEdited()
    markRenderEdited()
  }
  function changeSelected(key, value) {
    setSelected((prev) => ({ ...prev, [key]: value }))
    markRenderEdited()
  }

  // ---------------------------------------------------------------------------
  // Computed view state
  // ---------------------------------------------------------------------------

  const currentLine = useMemo(
    () => lines[activeIndex] || { bengali: '', urdu: '', start: 0, end: 0 },
    [lines, activeIndex],
  )

  const backgroundUrl = useMemo(
    () => assetUrl('background', selected.background),
    [selected.background],
  )
  const musicUrl = useMemo(() => assetUrl('music', selected.music), [selected.music])
  const overlayActive = !!selected.overlay

  const stageLabel = useMemo(() => {
    if (busy === 'script') return 'Generating script…'
    if (busy === 'audio') return 'Synthesizing voiceover & timestamps…'
    if (busy === 'render') return 'Rendering with FFmpeg…'
    if (videoUrl) return 'Render complete'
    if (audioUrl) return 'Audio ready — ready to render'
    if (lines.length) return 'Script ready — generate audio next'
    return 'Idle — start with a topic'
  }, [busy, videoUrl, audioUrl, lines.length])

  // ---------------------------------------------------------------------------
  // Data loading
  // ---------------------------------------------------------------------------

  async function loadHealth() {
    try {
      const data = await api('/api/health')
      setHealth(data)
      if (data?.defaults) {
        setSettings((prev) => {
          const next = { ...prev }
          for (const k of Object.keys(prev)) {
            if (data.defaults[k] !== undefined) next[k] = data.defaults[k]
          }
          return next
        })
      }
    } catch (err) {
      pushLog(`Could not reach backend health check: ${err.message}`, 'warn')
    }
  }

  async function loadFonts() {
    try {
      const data = await api('/api/fonts')
      const nextFonts = {
        bengali: data.bengali || [],
        urdu: data.urdu || [],
      }
      setFonts(nextFonts)
      setSettings((prev) => reconcileFonts(prev, nextFonts))
    } catch (err) {
      pushLog(`Could not load caption fonts: ${err.message}`, 'warn')
    }
  }

  async function loadAssets() {
    try {
      const data = await api('/api/assets')
      const nextAssets = {
        background: data.background || [],
        music: data.music || [],
        overlay: data.overlay || [],
      }
      setAssets(nextAssets)
      setSelected((prev) => {
        const next = { ...prev }
        for (const kind of ['background', 'music', 'overlay']) {
          if (next[kind] && !nextAssets[kind].some((a) => a.name === next[kind])) {
            next[kind] = null
          }
        }
        return next
      })
    } catch (err) {
      pushLog(`Could not load assets: ${err.message}`, 'error')
    }
  }

  async function loadRuns() {
    try {
      const data = await api('/api/runs')
      setRuns(data.runs || [])
    } catch (err) {
      pushLog(`Could not load history: ${err.message}`, 'warn')
    }
  }

  // ---------------------------------------------------------------------------
  // Pipeline actions
  // ---------------------------------------------------------------------------

  async function generateScript() {
    if (busy) return
    const t = topic.trim()
    if (!t) {
      pushLog('Enter a topic first.', 'warn')
      return
    }
    setBusy('script')
    setErrorBanner(null)
    pushLog(`Requesting script from "${settings.provider}" provider for: ${t}`)
    try {
      const data = await postJson('/api/script/generate', {
        topic: t,
        provider: settings.provider,
      })
      const title = data.script?.title || t
      const nextLines = estimateTimings(data.script?.lines || [])
      setRunId(data.run_id)
      setScriptTitle(title)
      setLines(nextLines)
      setActiveIndex(0)
      setAudioUrl(null)
      setVideoUrl(null)
      setAudioDuration(0)
      setAudioStale(false)
      setRenderStale(false)
      setActiveStep('voice')
      setOpenSection('voice')
      pushLog(
        `Script ready — ${nextLines.length} lines · "${title}" · run ${data.run_id}`,
        'success',
      )
      await loadRuns()
    } catch (err) {
      pushLog(err.message, 'error')
    } finally {
      setBusy(null)
    }
  }

  function collectLines() {
    return lines.map((l) => ({
      bengali: (l.bengali || '').trim(),
      urdu: (l.urdu || '').trim(),
      style: (l.style || '').trim(),
      start: Number.isFinite(Number(l.start)) ? Number(l.start) : 0,
      end: Number.isFinite(Number(l.end)) ? Number(l.end) : 0,
    }))
  }

  async function generateAudio() {
    if (busy) return
    const payloadLines = collectLines()
    if (!payloadLines.length) {
      pushLog('Add at least one script line before generating audio.', 'warn')
      return
    }
    const emptyIdx = payloadLines.findIndex((l) => !l.bengali)
    if (emptyIdx !== -1) {
      pushLog(`Line ${emptyIdx + 1} has no Bengali text. Fill it in before generating audio.`, 'warn')
      setActiveIndex(emptyIdx)
      return
    }
    setBusy('audio')
    setErrorBanner(null)
    pushLog(
      `Synthesizing voiceover (${settings.tts_engine}) for ${payloadLines.length} lines…`,
    )
    try {
      const data = await postJson('/api/audio/generate', {
        run_id: runId || undefined,
        topic: topic.trim(),
        title: scriptTitle || topic.trim(),
        lines: payloadLines,
        settings: { ...settings },
        align: 'auto',
      })
      setRunId(data.run_id)
      setLines(
        (data.lines || []).map((l) => ({
          bengali: l.bengali || '',
          urdu: l.urdu || '',
          style: l.style || '',
          start: Number(l.start) || 0,
          end: Number(l.end) || 0,
        })),
      )
      setActiveIndex(0)
      setAudioUrl(data.audio_url ? `${data.audio_url}&t=${Date.now()}` : null)
      setVideoUrl(null)
      setAudioDuration(data.duration || 0)
      setAudioStale(false)
      setRenderStale(false)
      setActiveStep('style')
      setOpenSection('captions')
      if (data.quota) {
        setHealth((prev) => (prev ? { ...prev, quota: data.quota } : prev))
      }
      for (const warning of data.warnings || []) pushLog(warning, 'warn')
      pushLog(
        `Voiceover ready — ${Number(data.duration || 0).toFixed(1)}s · timestamps synced`,
        'success',
      )
      await loadRuns()
    } catch (err) {
      pushLog(err.message, 'error')
    } finally {
      setBusy(null)
    }
  }

  async function renderVideo() {
    if (busy) return
    if (!runId) {
      pushLog('Generate audio & timestamps first to create a run.', 'warn')
      return
    }
    if (!audioUrl) {
      pushLog('Generate audio & timestamps before rendering the final video.', 'warn')
      return
    }
    const payloadLines = collectLines()
    if (!payloadLines.length) {
      pushLog('No script lines to render.', 'warn')
      return
    }
    const bad = payloadLines.findIndex((l) => !l.bengali || !(l.end > l.start))
    if (bad !== -1) {
      pushLog(
        `Line ${bad + 1} needs Bengali text and an end time greater than its start time.`,
        'warn',
      )
      setActiveIndex(bad)
      return
    }
    const segments = payloadLines.map((l, i) => ({ index: i, ...l }))
    setBusy('render')
    setErrorBanner(null)
    pushLog('Rendering MP4 with FFmpeg (background, subtitles, watermark, audio mix)…')
    try {
      const data = await postJson('/api/render', {
        run_id: runId,
        topic: topic.trim(),
        title: scriptTitle || topic.trim(),
        lines: payloadLines,
        segments,
        settings: { ...settings },
        assets: {
          background: selected.background || null,
          music: selected.music || null,
          overlay: selected.overlay || null,
        },
        show_secondary: payloadLines.some((l) => l.urdu),
      })
      setVideoUrl(data.video_url ? `${data.video_url}&t=${Date.now()}` : null)
      setRenderStale(false)
      if (data.duration) setAudioDuration(data.duration)
      pushLog(
        `Render complete — ${Number(data.duration || 0).toFixed(1)}s MP4 is ready. Download it from the preview panel.`,
        'success',
      )
      await loadRuns()
    } catch (err) {
      pushLog(err.message, 'error')
    } finally {
      setBusy(null)
    }
  }

  async function uploadAsset({ kind, file }) {
    if (uploading) return
    setUploading(kind)
    pushLog(`Uploading ${kind} "${file.name}"…`)
    try {
      const form = new FormData()
      form.append('kind', kind)
      form.append('file', file)
      const asset = await api('/api/assets/upload', { method: 'POST', body: form })
      await loadAssets()
      setSelected((prev) => ({ ...prev, [kind]: asset.name }))
      markRenderEdited()
      pushLog(`Uploaded ${kind}: ${asset.name}`, 'success')
    } catch (err) {
      pushLog(err.message, 'error')
    } finally {
      setUploading(null)
    }
  }

  // ---------------------------------------------------------------------------
  // History
  // ---------------------------------------------------------------------------

  async function openRun(run) {
    if (busy) return
    setHistoryOpen(false)
    try {
      const data = await api(`/api/runs/${encodeURIComponent(run.run_id)}`)
      const r = data.run
      setRunId(r.run_id)
      setTopic(r.topic || '')
      setScriptTitle(r.title || '')

      const source = r.lines && r.lines.length ? r.lines : r.script?.lines || []
      let mapped = source.map((l) => ({
        bengali: l.bengali || '',
        urdu: l.urdu || '',
        style: l.style || '',
        start: l.start,
        end: l.end,
      }))
      if (r.segments && r.segments.length) {
        mapped = r.segments.map((s, i) => ({
          bengali: s.bengali ?? mapped[i]?.bengali ?? '',
          urdu: s.urdu ?? mapped[i]?.urdu ?? '',
          style: mapped[i]?.style ?? '',
          start: Number(s.start) || 0,
          end: Number(s.end) || 0,
        }))
      }
      const hasTimes =
        mapped.length > 0 &&
        mapped.every(
          (l) =>
            l.start !== undefined &&
            l.end !== undefined &&
            Number.isFinite(Number(l.start)) &&
            Number.isFinite(Number(l.end)) &&
            Number(l.end) > Number(l.start),
        )
      const nextLines = hasTimes
        ? mapped.map((l) => ({ ...l, start: Number(l.start), end: Number(l.end) }))
        : estimateTimings(mapped)
      setLines(nextLines)
      setActiveIndex(0)

      setSettings(reconcileFonts(normalizeSettings(r.settings), fonts))
      setSelected({
        background: r.assets?.background || null,
        music: r.assets?.music || null,
        overlay: r.assets?.overlay || null,
      })

      setAudioUrl(r.audio_url ? `${r.audio_url}&t=${Date.now()}` : null)
      setVideoUrl(r.video_url ? `${r.video_url}&t=${Date.now()}` : null)
      setAudioDuration(r.audio_duration || r.render_duration || 0)
      setAudioStale(false)
      setRenderStale(false)
      setActiveStep('script')
      setErrorBanner(null)
      pushLog(`Loaded run ${r.run_id} — ${nextLines.length} lines`, 'info')
    } catch (err) {
      pushLog(`Could not open run: ${err.message}`, 'error')
    }
  }

  // ---------------------------------------------------------------------------
  // Effects
  // ---------------------------------------------------------------------------

  useEffect(() => {
    function onDocClick(event) {
      if (historyEl.current && !historyEl.current.contains(event.target)) {
        setHistoryOpen(false)
      }
    }
    document.addEventListener('click', onDocClick)
    ;(async () => {
      await loadHealth()
      await Promise.all([loadAssets(), loadRuns(), loadFonts()])
      pushLog('Studio ready. Enter a topic or open a past run from History.', 'info')
    })()
    return () => document.removeEventListener('click', onDocClick)
  }, [])

  useEffect(() => {
    if (logEl.current) logEl.current.scrollTop = logEl.current.scrollHeight
  }, [logs, logsOpen])

  const steps = [
    {
      key: 'script',
      num: 1,
      label: 'Script',
      icon: Sparkles,
      section: 'concept',
      done: lines.length > 0,
      stale: false,
    },
    {
      key: 'voice',
      num: 2,
      label: 'Voice',
      icon: Mic2,
      section: 'voice',
      done: !!audioUrl,
      stale: audioStale,
    },
    {
      key: 'style',
      num: 3,
      label: 'Style',
      icon: Type,
      section: 'captions',
      done: !!videoUrl || activeStep === 'render',
      stale: false,
    },
    {
      key: 'render',
      num: 4,
      label: 'Render',
      icon: Film,
      section: 'background',
      done: !!videoUrl,
      stale: renderStale,
    },
  ]

  function goToStep(step) {
    if (busy) return
    setActiveStep(step.key)
    setOpenSection(step.section)
  }

  const hasLines = lines.length > 0
  const emptyLine = lines.findIndex((line) => !(line.bengali || '').trim())

  function currentAction() {
    if (activeStep === 'voice') {
      return {
        label: 'Generate Voice',
        icon: Mic2,
        busyKey: 'audio',
        disabled: !!busy || !hasLines || emptyLine !== -1,
        run: generateAudio,
        hint:
          busy === 'audio'
            ? 'Synthesizing voiceover & timestamps…'
            : !hasLines
              ? 'Generate or write a script first.'
              : emptyLine !== -1
                ? `Line ${emptyLine + 1} needs Bengali text before voiceover.`
                : audioUrl
                  ? 'Regenerate the voiceover after any script edit.'
                  : `Creates the voiceover and syncs ${lines.length} lines.`,
      }
    }
    if (activeStep === 'style') {
      return {
        label: 'Continue to Render',
        icon: ArrowRight,
        disabled: !!busy,
        run: () => goToStep(steps[3]),
        hint: 'Adjust captions, background, music or watermark — the preview updates live.',
      }
    }
    if (activeStep === 'render') {
      return {
        label: 'Render Video',
        icon: Film,
        busyKey: 'render',
        disabled: !!busy || !audioUrl || audioStale,
        run: renderVideo,
        hint:
          busy === 'render'
            ? 'Rendering with FFmpeg…'
            : audioStale
              ? 'Voiceover is out of date — regenerate voice before rendering.'
              : !audioUrl
                ? 'Generate the voiceover first, then render.'
                : videoUrl
                  ? 'Re-render to apply your latest changes.'
                  : 'Bakes captions, music, overlay and watermark into an MP4.',
      }
    }
    return {
      label: 'Generate Script',
      icon: Sparkles,
      busyKey: 'script',
      disabled: !!busy || !topic.trim(),
      run: generateScript,
      hint:
        busy === 'script'
          ? 'Writing poetry…'
          : !topic.trim()
            ? 'Enter a topic above to unlock this step.'
            : hasLines
              ? 'Regenerates a fresh poem for the current topic.'
              : 'Writes the bilingual poem from your topic.',
    }
  }

  const action = currentAction()

  return (
    <div className="flex h-screen min-h-0 flex-col overflow-hidden bg-ink text-slate-200">
      {/* ================= Header ================= */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-line bg-panel/90 px-4 backdrop-blur">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-gold/30 bg-gradient-to-br from-gold/25 to-gold/5 text-gold shadow-[0_0_24px_-6px_rgba(232,176,106,0.5)]">
            <Clapperboard className="w-4 h-4" />
          </div>
          <div className="min-w-0 leading-tight">
            <div className="flex items-baseline gap-2">
              <h1 className="truncate text-[15px] font-extrabold tracking-tight text-white">
                Kobita<span className="text-gold"> Studio</span>
              </h1>
              <span className="hidden rounded border border-line bg-panel-2 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.12em] text-slate-500 sm:inline-block">
                Video Harness
              </span>
            </div>
            <p className="truncate text-[10.5px] font-medium text-slate-500">
              {scriptTitle || 'Bilingual poetry reel workbench'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {/* Run indicator */}
          <div
            className="hidden items-center gap-2 rounded-lg border border-line bg-panel-2 px-2.5 py-1.5 text-[10.5px] md:flex"
            title={runId || 'No run created yet'}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                runId
                  ? 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]'
                  : 'bg-slate-600'
              }`}
            ></span>
            <span className="font-medium text-slate-400">
              {runId ? shortRunId(runId) : 'New session'}
            </span>
          </div>

          {/* History dropdown */}
          <div ref={historyEl} className="relative">
            <button
              className={`btn btn-secondary !py-1.5 ${
                historyOpen ? '!border-gold/40 !text-gold' : ''
              }`}
              onClick={(e) => {
                e.stopPropagation()
                setHistoryOpen((open) => !open)
              }}
            >
              <History className="w-3.5 h-3.5" />
              History
              {runs.length > 0 && (
                <span className="rounded-full bg-panel-3 px-1.5 py-0.5 text-[9.5px] font-mono text-slate-400">
                  {runs.length}
                </span>
              )}
              <ChevronDown
                className={`w-3.5 h-3.5 transition-transform ${
                  historyOpen ? 'rotate-180' : ''
                }`}
              />
            </button>

            {historyOpen && (
              <div
                className="absolute right-0 z-50 mt-2 w-[330px] overflow-hidden rounded-xl border border-line bg-[#0f1219] shadow-[0_24px_60px_-12px_rgba(0,0,0,0.9)]"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="flex items-center justify-between border-b border-line px-3 py-2.5">
                  <span className="text-[10.5px] font-bold uppercase tracking-[0.12em] text-slate-400">
                    Saved runs
                  </span>
                  <button
                    className="icon-btn !h-6 !w-6"
                    title="Refresh history"
                    onClick={() => loadRuns()}
                  >
                    <RefreshCw className="w-3 h-3" />
                  </button>
                </div>

                <div className="panel-scroll max-h-[340px]">
                  {!runs.length && (
                    <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
                      <FolderOpen className="w-5 h-5 text-slate-600" />
                      <p className="text-[11.5px] text-slate-500">
                        No saved runs yet. Generated scripts and renders will appear here.
                      </p>
                    </div>
                  )}

                  {runs.map((run) => (
                    <button
                      key={run.run_id}
                      className={`flex w-full items-start gap-3 border-b border-line-soft px-3 py-2.5 text-left transition last:border-b-0 hover:bg-panel-2 ${
                        run.run_id === runId ? 'bg-gold/5' : ''
                      }`}
                      onClick={() => openRun(run)}
                    >
                      <div
                        className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-line bg-panel-2 ${
                          run.has_video
                            ? 'text-gold'
                            : run.has_audio
                              ? 'text-sky-300'
                              : 'text-slate-500'
                        }`}
                      >
                        {run.has_video ? (
                          <Film className="w-3.5 h-3.5" />
                        ) : run.has_audio ? (
                          <Mic2 className="w-3.5 h-3.5" />
                        ) : (
                          <Clock3 className="w-3.5 h-3.5" />
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[12px] font-bold text-slate-200">
                          {run.title || run.topic || 'Untitled run'}
                        </p>
                        <p className="mt-0.5 truncate text-[10px] text-slate-500">
                          {run.topic || run.run_id}
                        </p>
                        <div className="mt-1.5 flex items-center gap-2">
                          <span className="font-mono text-[9.5px] text-slate-600">
                            {runTimeLabel(run.updated_at || run.created_at)}
                          </span>
                          <span
                            className={`chip ${
                              run.has_video
                                ? 'bg-gold/12 text-gold'
                                : run.has_audio
                                  ? 'bg-sky-400/10 text-sky-300'
                                  : 'bg-slate-500/10 text-slate-400'
                            }`}
                          >
                            {run.has_video ? 'MP4' : run.has_audio ? 'Audio' : 'Script'}
                          </span>
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* ================= Stepper + primary action ================= */}
      <div className="shrink-0 border-b border-line bg-panel/70">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5">
          <nav
            className="flex min-w-0 flex-1 flex-wrap items-center gap-1"
            aria-label="Studio steps"
          >
            {steps.map((step, i) => {
              const Icon = step.icon
              const isActive = activeStep === step.key
              const isBusy =
                (step.key === 'script' && busy === 'script') ||
                (step.key === 'voice' && busy === 'audio') ||
                (step.key === 'render' && busy === 'render')
              return (
                <div key={step.key} className="flex items-center gap-1">
                  {i > 0 && (
                    <div
                      className={`h-px w-2 shrink-0 sm:w-4 ${
                        steps[i - 1].done ? 'bg-gold/45' : 'bg-line'
                      }`}
                    ></div>
                  )}
                  <button
                    type="button"
                    className={`group flex items-center gap-2 rounded-lg border px-2 py-1.5 transition ${
                      isActive
                        ? 'border-gold/50 bg-gold/10'
                        : 'border-transparent hover:border-line hover:bg-panel-2'
                    }`}
                    disabled={!!busy}
                    title={
                      step.stale
                        ? `${step.label} — output is out of date`
                        : step.label
                    }
                    onClick={() => goToStep(step)}
                    aria-current={isActive ? 'step' : undefined}
                  >
                    <span
                      className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[10.5px] font-extrabold transition ${
                        isBusy
                          ? 'border-gold bg-gold text-ink'
                          : step.done
                            ? 'border-gold/50 bg-gold/15 text-gold'
                            : isActive
                              ? 'border-gold/60 bg-panel-2 text-gold'
                              : 'border-line bg-panel-2 text-slate-500 group-hover:text-slate-300'
                      }`}
                    >
                      {isBusy ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : step.done ? (
                        <Check className="w-3.5 h-3.5" strokeWidth={3} />
                      ) : (
                        step.num
                      )}
                    </span>
                    <Icon
                      className={`hidden h-3.5 w-3.5 shrink-0 sm:inline ${
                        isActive ? 'text-gold' : 'text-slate-500'
                      }`}
                    />
                    <span
                      className={`text-[11.5px] font-bold tracking-tight ${
                        isActive
                          ? 'text-gold-soft'
                          : step.done
                            ? 'text-slate-200'
                            : 'text-slate-500 group-hover:text-slate-300'
                      }`}
                    >
                      {step.label}
                    </span>
                    {step.stale && (
                      <span className="chip bg-amber-400/12 text-[9px] text-amber-300">
                        out of date
                      </span>
                    )}
                  </button>
                </div>
              )
            })}
          </nav>

          <div className="flex w-full flex-col gap-1 sm:w-auto sm:min-w-[280px] sm:max-w-[380px] sm:flex-1">
            <button
              type="button"
              className="btn btn-primary w-full"
              disabled={action.disabled}
              title={action.disabled ? action.hint : undefined}
              onClick={action.run}
            >
              {action.busyKey === busy ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <action.icon className="w-4 h-4" />
              )}
              {action.busyKey === busy
                ? busy === 'script'
                  ? 'Writing poetry…'
                  : busy === 'audio'
                    ? 'Generating voice…'
                    : 'Rendering video…'
                : action.label}
            </button>
            <p
              className={`flex items-start gap-1.5 px-1 text-[10.5px] leading-snug ${
                action.disabled ? 'text-amber-300/80' : 'text-slate-500'
              }`}
            >
              {action.disabled ? (
                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-amber-400/80" />
              ) : (
                <Info className="mt-0.5 h-3 w-3 shrink-0 text-slate-600" />
              )}
              <span>{action.hint}</span>
            </p>
          </div>
        </div>
      </div>

      {/* ================= 3-panel studio ================= */}
      <main className="grid min-h-0 flex-1 grid-cols-[326px_minmax(380px,1fr)_372px] overflow-x-auto overflow-y-hidden">
        <div className="h-full min-h-0 min-w-0">
          <SidebarControls
            settings={settings}
            selected={selected}
            topic={topic}
            assets={assets}
            fonts={fonts}
            captionTab={captionTab}
            busy={busy}
            uploading={uploading}
            health={health}
            openSection={openSection}
            onOpenSectionChange={setOpenSection}
            onTopicChange={setTopic}
            onSettingsChange={changeSetting}
            onSelectedChange={changeSelected}
            onCaptionTabChange={setCaptionTab}
            onCaptionChange={(lang, patch) => {
              setSettings((prev) => {
                const next = { ...prev }
                for (const [key, value] of Object.entries(patch || {})) {
                  next[`${lang}_${key}`] = value
                }
                return next
              })
              markRenderEdited()
            }}
            onGenerateScript={generateScript}
            onUpload={uploadAsset}
          />
        </div>

        <div className="h-full min-h-0 min-w-0">
          <PreviewCanvas
            activeIndex={activeIndex}
            onActiveIndexChange={setActiveIndex}
            backgroundUrl={backgroundUrl}
            overlayActive={overlayActive}
            watermarkText={settings.watermark_text}
            watermarkPosition={settings.watermark_position}
            settings={settings}
            fonts={fonts}
            busy={busy}
            line={currentLine}
            lines={lines}
            audioUrl={audioUrl}
            audioDuration={audioDuration}
            musicUrl={musicUrl}
            bgmVolume={settings.bgm_volume}
            bgmFadeOutSec={settings.bgm_fade_out_sec}
            videoUrl={videoUrl}
            onCaptionChange={(lang, patch) =>
              setSettings((prev) => {
                const next = { ...prev }
                for (const [key, value] of Object.entries(patch || {})) {
                  next[`${lang}_${key}`] = value
                }
                return next
              })
            }
            onCaptionSelect={setCaptionTab}
          />
        </div>

        <div className="h-full min-h-0 min-w-0">
          <ScriptEditor
            lines={lines}
            activeIndex={activeIndex}
            dirty={audioStale}
            onLinesChange={changeLines}
            onActiveIndexChange={setActiveIndex}
          />
        </div>
      </main>

      {/* ================= Error banner ================= */}
      {errorBanner && (
        <div className="shrink-0 border-t border-rose-500/30 bg-rose-500/10">
          <div className="flex items-start gap-2 px-4 py-2">
            <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <p className="min-w-0 flex-1 whitespace-pre-wrap break-words text-[11.5px] leading-relaxed text-rose-200">
              {errorBanner.message}
            </p>
            <button
              className="icon-btn shrink-0 !h-6 !w-6"
              title="Dismiss error"
              onClick={() => setErrorBanner(null)}
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* ================= Footer: status + collapsible logs ================= */}
      <footer className="shrink-0 border-t border-line bg-panel/95 backdrop-blur">
        <div className="flex items-center gap-3 px-4 py-2">
          <div className="flex min-w-0 flex-1 items-center gap-1.5 text-[10.5px] font-medium text-slate-500">
            {busy ? (
              <Loader2 className="w-3 h-3 shrink-0 animate-spin text-gold" />
            ) : (
              <span
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                  videoUrl
                    ? 'bg-emerald-400'
                    : audioUrl
                      ? 'bg-sky-400'
                      : 'bg-slate-600'
                }`}
              ></span>
            )}
            <span className="truncate">{stageLabel}</span>
            {(audioStale || renderStale) && (
              <span className="chip shrink-0 bg-amber-400/12 text-[9px] text-amber-300">
                output out of date
              </span>
            )}
          </div>
          <button
            className={`btn btn-ghost shrink-0 !px-2 !py-1.5 !text-[11px] ${
              logsOpen ? '!text-slate-300' : ''
            }`}
            onClick={() => setLogsOpen((open) => !open)}
          >
            <TerminalSquare className="w-3.5 h-3.5" />
            Logs
            {logs.some((l) => l.level === 'error') && (
              <span className="rounded-full bg-rose-500/20 px-1.5 py-0.5 font-mono text-[9px] text-rose-300">
                {logs.filter((l) => l.level === 'error').length}
              </span>
            )}
            <ChevronUp
              className={`w-3.5 h-3.5 transition-transform ${logsOpen ? '' : 'rotate-180'}`}
            />
          </button>
        </div>

        {/* Live log / error panel */}
        {logsOpen && (
          <div className="border-t border-line bg-[#07090d]">
            <div
              ref={logEl}
              className="panel-scroll h-[104px] px-4 py-2 font-mono text-[10.5px] leading-[1.7]"
            >
              {!logs.length && (
                <div className="pt-1 text-slate-600">
                  Pipeline output and errors will stream here…
                </div>
              )}
              {logs.map((entry) => (
                <div
                  key={entry.id}
                  className="flex items-start gap-2 whitespace-pre-wrap break-words"
                >
                  <span className="shrink-0 select-none text-slate-600">{entry.t}</span>
                  {entry.level === 'error' ? (
                    <CircleAlert className="mt-[3px] h-3 w-3 shrink-0 text-rose-400" />
                  ) : entry.level === 'success' ? (
                    <CircleCheck className="mt-[3px] h-3 w-3 shrink-0 text-emerald-400" />
                  ) : entry.level === 'warn' ? (
                    <Info className="mt-[3px] h-3 w-3 shrink-0 text-amber-400" />
                  ) : (
                    <span className="mt-[6px] h-1 w-1 shrink-0 rounded-full bg-slate-600"></span>
                  )}
                  <span
                    className={
                      entry.level === 'error'
                        ? 'text-rose-300'
                        : entry.level === 'success'
                          ? 'text-emerald-200/90'
                          : entry.level === 'warn'
                            ? 'text-amber-200/90'
                            : 'text-slate-400'
                    }
                  >
                    {entry.message}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </footer>
    </div>
  )
}
