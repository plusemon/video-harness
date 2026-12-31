import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import {
  Clapperboard,
  History,
  ChevronDown,
  RefreshCw,
  Check,
  Loader2,
  Film,
  Plus,
  Trash2,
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
  Moon,
  Sun,
  Monitor,
} from 'lucide-react'
import SidebarControls from './components/SidebarControls.jsx'
import PreviewCanvas from './components/PreviewCanvas.jsx'
import ScriptEditor from './components/ScriptEditor.jsx'
import { CAPTION_DEFAULTS } from './captions.js'
import {
  FALLBACK_BACKGROUND_EFFECTS,
  FALLBACK_MOOD_RULES,
  resolveBackgroundEffect,
} from './backgroundEffects.js'
import { validateAudioLines } from './speechTags.js'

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

function postJson(path, body, timeoutMs = 0) {
  const controller = timeoutMs > 0 ? new AbortController() : null
  const timer =
    controller && timeoutMs > 0
      ? setTimeout(() => controller.abort(), timeoutMs)
      : null
  return api(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: controller?.signal,
  })
    .catch((err) => {
      if (err?.name === 'AbortError') {
        throw new Error(
          'The request timed out. The AI provider may still be busy — please try again.',
        )
      }
      throw err
    })
    .finally(() => {
      if (timer) clearTimeout(timer)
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

const THEME_KEY = 'kobita-studio-theme'
const THEME_CHOICES = ['dark', 'light', 'system']

function readThemeChoice() {
  try {
    const saved = localStorage.getItem(THEME_KEY)
    if (THEME_CHOICES.includes(saved)) return saved
  } catch {
    /* storage can be unavailable */
  }
  return 'dark'
}

const initialSettings = {
  provider: 'auto',
  tts_engine: 'edge-tts',
  tts_model: 'gemini-3.8-flash-tts',
  elevenlabs_model: 'eleven_v3',
  voice: '',
  voice_volume: 1.0,
  bgm_volume: 0.15,
  bgm_fade_out_sec: 2.0,
  bg_effect: 'auto',
  bg_effect_intensity: 1.0,
  overlay_source: 'asset',
  overlay_count: 110,
  overlay_speed: 1.0,
  overlay_direction: 'up',
  overlay_size: 1.0,
  overlay_twinkle: 1.0,
  overlay_opacity: 0.35,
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
  // Runs saved before background presets existed always used Ken Burns.
  if (source.bg_effect === undefined && Object.keys(source).length) {
    next.bg_effect = 'classic_ken_burns'
    next.bg_effect_intensity = 1.0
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
  const [scriptMood, setScriptMood] = useState('')
  const [scriptOptions, setScriptOptions] = useState({
    tone: 'auto',
    lineCount: 'auto',
    audience: '',
  })
  const [scriptWarnings, setScriptWarnings] = useState([])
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
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  const [deletingId, setDeletingId] = useState(null)
  const [logsOpen, setLogsOpen] = useState(false)
  const [logs, setLogs] = useState([])

  const [themeChoice, setThemeChoice] = useState(readThemeChoice)
  const [activeStep, setActiveStep] = useState('script')
  const [openSection, setOpenSection] = useState('concept')
  const [errorBanner, setErrorBanner] = useState(null)
  const [audioStale, setAudioStale] = useState(false)
  const [renderStale, setRenderStale] = useState(false)

  const logSeq = useRef(0)
  const historyEl = useRef(null)
  const logEl = useRef(null)
  const autoSaveTimer = useRef(null)
  const skipNextAutoSave = useRef(false)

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
    if (['tts_engine', 'tts_model', 'elevenlabs_model', 'voice', 'voice_volume'].includes(key)) {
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
  const overlaySource = settings.overlay_source || 'asset'
  const overlayUrl = useMemo(
    () =>
      overlaySource === 'asset'
        ? assetUrl('overlay', selected.overlay)
        : null,
    [overlaySource, selected.overlay],
  )
  const overlayActive =
    overlaySource === 'generated' ||
    (overlaySource === 'asset' && !!selected.overlay)
  const overlayParams = useMemo(
    () => ({
      count: Number(settings.overlay_count) || 110,
      speed: Number(settings.overlay_speed) || 1.0,
      direction: settings.overlay_direction || 'up',
      size: Number(settings.overlay_size) || 1.0,
      twinkle:
        settings.overlay_twinkle === undefined
          ? 1.0
          : Number(settings.overlay_twinkle),
    }),
    [
      settings.overlay_count,
      settings.overlay_speed,
      settings.overlay_direction,
      settings.overlay_size,
      settings.overlay_twinkle,
    ],
  )

  const effectCatalog = health?.background_effects?.length
    ? health.background_effects
    : FALLBACK_BACKGROUND_EFFECTS
  const effectMoodRules = health?.background_effect_moods?.length
    ? health.background_effect_moods
    : FALLBACK_MOOD_RULES
  const resolvedBackgroundEffect = resolveBackgroundEffect(
    settings.bg_effect,
    scriptMood,
    effectMoodRules,
  )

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
    setScriptWarnings([])
    pushLog(`Requesting script from "${settings.provider}" provider for: ${t}`)
    try {
      const data = await postJson(
        '/api/script/generate',
        {
          topic: t,
          provider: settings.provider,
          tone: scriptOptions.tone === 'auto' ? '' : scriptOptions.tone,
          line_count:
            scriptOptions.lineCount === 'auto' ? null : Number(scriptOptions.lineCount),
          audience: scriptOptions.audience.trim(),
        },
        150000,
      )
      const title = data.script?.title || t
      const nextLines = estimateTimings(data.script?.lines || [])
      const warnings = Array.isArray(data.warnings) ? data.warnings : []
      setRunId(data.run_id)
      setScriptTitle(title)
      setScriptMood(data.script?.mood || '')
      setLines(nextLines)
      setActiveIndex(0)
      setScriptWarnings(warnings)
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
      if (warnings.length) {
        pushLog(`Script warnings: ${warnings.join(' · ')}`, 'warn')
      }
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
    const audioIssues = validateAudioLines(payloadLines)
    if (audioIssues.length) {
      pushLog(audioIssues[0].message, 'warn')
      setActiveIndex(audioIssues[0].index)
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
        mood: scriptMood,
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
        mood: scriptMood,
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
      const motion = data.background_effect?.label || data.background_effect?.resolved
      pushLog(
        `Render complete — ${Number(data.duration || 0).toFixed(1)}s MP4 is ready${motion ? ` · background: ${motion}` : ''}. Download it from the preview panel.`,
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
  // Session + history
  // ---------------------------------------------------------------------------

  function cancelAutoSave() {
    if (autoSaveTimer.current) {
      clearTimeout(autoSaveTimer.current)
      autoSaveTimer.current = null
    }
  }

  function resetSession() {
    if (busy) return
    cancelAutoSave()
    skipNextAutoSave.current = false
    setRunId(null)
    setTopic('')
    setScriptTitle('')
    setScriptMood('')
    setScriptOptions({ tone: 'auto', lineCount: 'auto', audience: '' })
    setScriptWarnings([])
    setLines([])
    setActiveIndex(0)
    setSettings(reconcileFonts({ ...initialSettings }, fonts))
    setSelected({ background: null, music: null, overlay: null })
    setAudioUrl(null)
    setVideoUrl(null)
    setAudioDuration(0)
    setAudioStale(false)
    setRenderStale(false)
    setActiveStep('script')
    setOpenSection('concept')
    setCaptionTab('bengali')
    setErrorBanner(null)
    setHistoryOpen(false)
    setConfirmDeleteId(null)
    pushLog('Started a new session.', 'info')
  }

  async function deleteRun(run) {
    if (busy || deletingId) return
    const id = run.run_id
    const path = `/api/runs/${encodeURIComponent(id)}`
    setDeletingId(id)
    try {
      try {
        await api(path, { method: 'DELETE' })
      } catch (err) {
        const msg = String(err?.message || '')
        // Already gone on the server — treat as a successful delete.
        if (msg.includes('HTTP 404')) {
          // Fall through and refresh the list below.
        } else if (
          err instanceof TypeError ||
          /Failed to fetch|NetworkError|Load failed/i.test(msg) ||
          /HTTP 405|HTTP 501/.test(msg)
        ) {
          // Some proxies/browsers block DELETE; retry with a POST fallback.
          await api(`${path}/delete`, { method: 'POST' })
        } else {
          throw err
        }
      }
      setRuns((prev) => prev.filter((r) => r.run_id !== id))
      setConfirmDeleteId(null)
      if (id === runId) {
        resetSession()
      }
      pushLog(`Deleted project ${id}.`, 'success')
    } catch (err) {
      pushLog(`Could not delete project: ${err.message}`, 'error')
    } finally {
      setDeletingId(null)
    }
  }

  async function openRun(run) {
    if (busy) return
    setHistoryOpen(false)
    setConfirmDeleteId(null)
    try {
      const data = await api(`/api/runs/${encodeURIComponent(run.run_id)}`)
      const r = data.run
      cancelAutoSave()
      // Loading a project must not overwrite it with the previous session's state.
      skipNextAutoSave.current = true
      setRunId(r.run_id)
      setTopic(r.topic || '')
      setScriptTitle(r.title || '')
      setScriptWarnings([])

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
      setScriptMood(r.script?.mood || r.mood || '')
      const savedOpts = r.script_options || {}
      setScriptOptions({
        tone: savedOpts.tone || 'auto',
        lineCount:
          savedOpts.line_count === null || savedOpts.line_count === undefined
            ? 'auto'
            : String(savedOpts.line_count),
        audience: savedOpts.audience || '',
      })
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
    const root = document.documentElement
    const media = window.matchMedia('(prefers-color-scheme: light)')
    const apply = () => {
      const resolved =
        themeChoice === 'system' ? (media.matches ? 'light' : 'dark') : themeChoice
      root.dataset.theme = resolved
      root.dataset.themeChoice = themeChoice
      try {
        localStorage.setItem(THEME_KEY, themeChoice)
      } catch {
        /* storage can be unavailable */
      }
    }
    apply()
    if (themeChoice !== 'system') return undefined
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [themeChoice])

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

  // Persist editable project state so reopening from History restores everything
  // (music/background/overlay selections, captions, voice settings, script edits).
  useEffect(() => {
    if (!runId) return undefined
    if (skipNextAutoSave.current) {
      skipNextAutoSave.current = false
      return undefined
    }
    const payload = {
      topic: topic.trim(),
      title: scriptTitle.trim() || topic.trim(),
      mood: scriptMood,
      lines: collectLines(),
      settings: { ...settings },
      assets: {
        background: selected.background || null,
        music: selected.music || null,
        overlay: selected.overlay || null,
      },
      script_options: {
        tone: scriptOptions.tone === 'auto' ? '' : scriptOptions.tone,
        line_count:
          scriptOptions.lineCount === 'auto' ? null : Number(scriptOptions.lineCount),
        audience: scriptOptions.audience.trim(),
      },
    }
    if (autoSaveTimer.current) clearTimeout(autoSaveTimer.current)
    autoSaveTimer.current = setTimeout(async () => {
      try {
        await api(`/api/runs/${encodeURIComponent(runId)}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        })
      } catch (err) {
        pushLog(`Could not save project state: ${err.message}`, 'warn')
      }
    }, 600)
    return () => {
      if (autoSaveTimer.current) clearTimeout(autoSaveTimer.current)
    }
  }, [runId, topic, scriptTitle, scriptMood, scriptOptions, lines, settings, selected])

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
          ? 'Writing script…'
          : !topic.trim()
            ? 'Enter a topic above to unlock this step.'
            : hasLines
              ? 'Regenerates a fresh script for the current topic.'
              : 'Writes a Reel script from your topic.',
    }
  }

  const action = currentAction()

  return (
    <div className="flex h-screen min-h-0 flex-col overflow-hidden bg-ink text-fg">
      {/* ================= Top bar: brand + stepper + actions ================= */}
      <header className="topbar">
        <a className="brand" href="#" aria-label="Reel Studio home" onClick={(e) => e.preventDefault()}>
          <span className="brand-mark">
            <Clapperboard className="h-[18px] w-[18px]" />
          </span>
          <span className="brand-text">
            <span className="brand-line">
              Reel <span className="brand-accent">Studio</span>
              <span className="brand-tag">Video Harness</span>
            </span>
            <span className="brand-sub">{scriptTitle || 'Universal AI video Reel maker'}</span>
          </span>
        </a>

        <nav className="stepper" aria-label="Studio steps">
          {steps.map((step, i) => {
            const isActive = activeStep === step.key
            const isBusy =
              (step.key === 'script' && busy === 'script') ||
              (step.key === 'voice' && busy === 'audio') ||
              (step.key === 'render' && busy === 'render')
            return (
              <Fragment key={step.key}>
                {i > 0 && <span className="step-sep" aria-hidden="true"></span>}
                <button
                  type="button"
                  className={`step ${isActive ? 'active' : ''} ${step.done ? 'done' : ''}`}
                  disabled={!!busy}
                  title={
                    step.stale
                      ? `${step.label} — output is out of date`
                      : step.label
                  }
                  onClick={() => goToStep(step)}
                  aria-current={isActive ? 'step' : undefined}
                >
                  <span className="step-num">
                    {isBusy ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : step.done ? (
                      <Check className="h-3 w-3" strokeWidth={3} />
                    ) : (
                      step.num
                    )}
                  </span>
                  <span className="step-label">{step.label}</span>
                  {step.stale && (
                    <span
                      className="status-dot is-accent"
                      title="Output is out of date"
                      aria-label="Output is out of date"
                    ></span>
                  )}
                </button>
              </Fragment>
            )
          })}
        </nav>

        <div className="topbar-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={!!busy}
            title="Start a new project session"
            onClick={resetSession}
          >
            <Plus className="h-3.5 w-3.5" />
            New Session
          </button>

          <span className="run-pill" title={runId || 'No run created yet'}>
            <span className={`status-dot ${runId ? 'is-success' : ''}`}></span>
            {runId ? shortRunId(runId) : 'New session'}
          </span>

          <div className="theme-switch" role="group" aria-label="Theme">
            {[
              ['dark', 'Dark theme', Moon],
              ['light', 'Light theme', Sun],
              ['system', 'Match system theme', Monitor],
            ].map(([value, label, Icon]) => (
              <button
                key={value}
                type="button"
                className="theme-opt"
                data-theme-option={value}
                aria-pressed={themeChoice === value}
                aria-label={label}
                title={label}
                onClick={() => setThemeChoice(value)}
              >
                <Icon className="h-[15px] w-[15px]" />
              </button>
            ))}
          </div>

          <div ref={historyEl} className="relative">
            <button
              type="button"
              className={`btn btn-secondary ${historyOpen ? '!border-accent-line !text-accent-text' : ''}`}
              title="Open saved runs"
              onClick={(e) => {
                e.stopPropagation()
                setHistoryOpen((open) => !open)
              }}
            >
              <History className="h-3.5 w-3.5" />
              History
              {runs.length > 0 && <span className="count-pill">{runs.length}</span>}
              <ChevronDown
                className={`h-3.5 w-3.5 transition-transform ${
                  historyOpen ? 'rotate-180' : ''
                }`}
              />
            </button>

            {historyOpen && (
              <div
                className="popover absolute right-0 z-50 mt-2 w-[330px] overflow-hidden"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="flex items-center justify-between border-b border-line px-3 py-2">
                  <span className="section-title">Saved runs</span>
                  <button
                    type="button"
                    className="icon-btn"
                    title="Refresh history"
                    onClick={() => loadRuns()}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="panel-scroll max-h-[340px]">
                  {!runs.length && (
                    <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
                      <FolderOpen className="h-5 w-5 text-fg-3" />
                      <p className="text-[11.5px] leading-relaxed text-fg-3">
                        No saved runs yet. Generated scripts and renders will appear here.
                      </p>
                    </div>
                  )}

                  {runs.map((run) =>
                    confirmDeleteId === run.run_id ? (
                      <div
                        key={run.run_id}
                        className="flex items-center justify-between gap-2 border-b border-line-soft bg-danger-soft px-3 py-2.5 last:border-b-0"
                      >
                        <span className="min-w-0 flex-1 truncate text-[11.5px] font-bold text-danger">
                          Delete “{run.title || run.topic || 'Untitled run'}”?
                        </span>
                        <span className="flex shrink-0 items-center gap-1.5">
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={deletingId === run.run_id}
                            onClick={() => setConfirmDeleteId(null)}
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-danger btn-sm !text-danger"
                            disabled={!!busy || deletingId === run.run_id}
                            onClick={() => deleteRun(run)}
                          >
                            {deletingId === run.run_id ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Trash2 className="h-3.5 w-3.5" />
                            )}
                            Delete
                          </button>
                        </span>
                      </div>
                    ) : (
                      <div
                        key={run.run_id}
                        className={`flex items-start gap-1 border-b border-line-soft pr-1.5 transition last:border-b-0 hover:bg-surface ${
                          run.run_id === runId ? 'bg-accent-soft' : ''
                        }`}
                      >
                        <button
                          type="button"
                          className="flex min-w-0 flex-1 items-start gap-2.5 px-3 py-2.5 text-left"
                          onClick={() => openRun(run)}
                        >
                          <span
                            className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-[7px] border border-line bg-surface ${
                              run.has_video
                                ? 'text-accent-text'
                                : run.has_audio
                                  ? 'text-success'
                                  : 'text-fg-3'
                            }`}
                          >
                            {run.has_video ? (
                              <Film className="h-3.5 w-3.5" />
                            ) : run.has_audio ? (
                              <Mic2 className="h-3.5 w-3.5" />
                            ) : (
                              <Clock3 className="h-3.5 w-3.5" />
                            )}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-[12px] font-bold text-fg">
                              {run.title || run.topic || 'Untitled run'}
                            </span>
                            <span className="mt-0.5 block truncate text-[10.5px] text-fg-3">
                              {run.topic || run.run_id}
                            </span>
                            <span className="mt-1.5 flex items-center gap-2">
                              <span className="font-mono text-[10px] text-fg-3">
                                {runTimeLabel(run.updated_at || run.created_at)}
                              </span>
                              <span
                                className={`chip ${
                                  run.has_video
                                    ? 'chip-accent'
                                    : run.has_audio
                                      ? 'text-success'
                                      : ''
                                }`}
                              >
                                {run.has_video
                                  ? 'MP4'
                                  : run.has_audio
                                    ? 'Audio'
                                    : 'Script'}
                              </span>
                            </span>
                          </span>
                        </button>
                        <button
                          type="button"
                          className="icon-btn icon-btn-danger mt-2 shrink-0"
                          title="Delete project"
                          aria-label={`Delete project ${run.title || run.topic || run.run_id}`}
                          disabled={!!busy || !!deletingId}
                          onClick={(e) => {
                            e.stopPropagation()
                            setConfirmDeleteId(run.run_id)
                          }}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ),
                  )}
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            className="btn btn-primary"
            disabled={action.disabled}
            title={action.disabled ? action.hint : undefined}
            onClick={action.run}
          >
            {action.busyKey === busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <action.icon className="h-4 w-4" />
            )}
            {action.busyKey === busy
              ? busy === 'script'
                ? 'Writing script…'
                : busy === 'audio'
                  ? 'Generating voice…'
                  : 'Rendering video…'
              : action.label}
          </button>
        </div>
      </header>

      {/* ================= 3-panel studio ================= */}
      <main className="workspace">
        <SidebarControls
          settings={settings}
          selected={selected}
          topic={topic}
          scriptOptions={scriptOptions}
          onScriptOptionsChange={(key, value) =>
            setScriptOptions((prev) => ({ ...prev, [key]: value }))
          }
          assets={assets}
          fonts={fonts}
          captionTab={captionTab}
          busy={busy}
          uploading={uploading}
          health={health}
          effectCatalog={effectCatalog}
          captionAnimations={health?.caption_animations}
          resolvedBackgroundEffect={resolvedBackgroundEffect}
          scriptMood={scriptMood}
          openSection={openSection}
          onOpenSectionChange={setOpenSection}
          onTopicChange={setTopic}
          onSettingsChange={changeSetting}
          onQuotaChange={(quota) =>
            setHealth((prev) => (prev ? { ...prev, quota } : prev))
          }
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

        <PreviewCanvas
          activeIndex={activeIndex}
          onActiveIndexChange={setActiveIndex}
          backgroundUrl={backgroundUrl}
          overlayUrl={overlayUrl}
          overlaySource={overlaySource}
          overlayParams={overlayParams}
          overlayOpacity={
            settings.overlay_opacity === undefined
              ? 0.35
              : Number(settings.overlay_opacity)
          }
          overlayActive={overlayActive}
          backgroundEffect={resolvedBackgroundEffect}
          backgroundIntensity={settings.bg_effect_intensity}
          watermarkText={settings.watermark_text}
          watermarkPosition={settings.watermark_position}
          settings={settings}
          captionAnimations={health?.caption_animations}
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

        <ScriptEditor
          lines={lines}
          warnings={scriptWarnings}
          activeIndex={activeIndex}
          dirty={audioStale}
          ttsEngine={settings.tts_engine}
          onLinesChange={changeLines}
          onActiveIndexChange={setActiveIndex}
        />
      </main>

      {/* ================= Error banner ================= */}
      {errorBanner && (
        <div className="shrink-0 border-t border-danger-line bg-danger-soft">
          <div className="flex items-start gap-2 px-3.5 py-1.5">
            <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
            <p className="min-w-0 flex-1 whitespace-pre-wrap break-words text-[11.5px] leading-relaxed text-danger">
              {errorBanner.message}
            </p>
            <button
              type="button"
              className="icon-btn shrink-0"
              title="Dismiss error"
              onClick={() => setErrorBanner(null)}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* ================= Status bar: stage, action hint, collapsible logs ================= */}
      <footer className="app-footer">
        <div className="footer-bar">
          <span className="footer-status">
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-accent-text" />
            ) : (
              <span
                className={`status-dot ${
                  videoUrl ? 'is-success' : audioUrl ? 'is-accent' : ''
                }`}
              ></span>
            )}
            <span className="whitespace-nowrap">{stageLabel}</span>
            {(audioStale || renderStale) && (
              <span className="chip chip-danger shrink-0">Output out of date</span>
            )}
          </span>
          <span className="footer-sep" aria-hidden="true"></span>
          <span className={`footer-hint ${action.disabled ? 'is-warn' : ''}`}>
            {action.disabled ? (
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            ) : (
              <Info className="h-3.5 w-3.5 shrink-0" />
            )}
            <span>{action.hint}</span>
          </span>
          <button
            type="button"
            className={`btn btn-ghost btn-sm footer-logs ${logsOpen ? '!text-fg' : ''}`}
            title="Show pipeline logs"
            onClick={() => setLogsOpen((open) => !open)}
          >
            <TerminalSquare className="h-3.5 w-3.5" />
            Logs
            {logs.some((l) => l.level === 'error') && (
              <span className="count-pill !bg-danger-soft !text-danger">
                {logs.filter((l) => l.level === 'error').length}
              </span>
            )}
            <ChevronUp
              className={`h-3.5 w-3.5 transition-transform ${logsOpen ? '' : 'rotate-180'}`}
            />
          </button>
        </div>

        {/* Live log / error panel */}
        {logsOpen && (
          <div className="border-t border-line bg-ink">
            <div
              ref={logEl}
              className="panel-scroll h-[104px] px-3.5 py-2 font-mono text-[10.5px] leading-[1.7]"
            >
              {!logs.length && (
                <div className="pt-1 text-fg-3">
                  Pipeline output and errors will stream here…
                </div>
              )}
              {logs.map((entry) => (
                <div
                  key={entry.id}
                  className="flex items-start gap-2 whitespace-pre-wrap break-words"
                >
                  <span className="shrink-0 select-none text-fg-3">{entry.t}</span>
                  {entry.level === 'error' ? (
                    <CircleAlert className="mt-[3px] h-3 w-3 shrink-0 text-danger" />
                  ) : entry.level === 'success' ? (
                    <CircleCheck className="mt-[3px] h-3 w-3 shrink-0 text-success" />
                  ) : entry.level === 'warn' ? (
                    <Info className="mt-[3px] h-3 w-3 shrink-0 text-accent-text" />
                  ) : (
                    <span className="mt-[6px] h-1 w-1 shrink-0 rounded-full bg-line-control"></span>
                  )}
                  <span
                    className={
                      entry.level === 'error'
                        ? 'text-danger'
                        : entry.level === 'success'
                          ? 'text-success'
                          : entry.level === 'warn'
                            ? 'text-accent-text'
                            : 'text-fg-2'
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
