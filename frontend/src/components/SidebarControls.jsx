import { useEffect, useRef, useState } from 'react'
import {
  Image as ImageIcon,
  Music2,
  Film,
  Mic2,
  Palette,
  Type,
  Upload,
  Loader2,
  Check,
  Ban,
  Volume2,
  Waves,
  Captions,
  AlertTriangle,
  Wand2,
  ChevronDown,
  Play,
  Dices,
} from 'lucide-react'
import {
  FALLBACK_BACKGROUND_EFFECTS,
  effectLabel,
} from '../backgroundEffects.js'
import {
  FALLBACK_CAPTION_ANIMATIONS,
  findCaptionAnimation,
} from '../captionAnimations.js'
import {
  CANVAS_H,
  CANVAS_W,
  CAPTION_DEFAULTS,
  CAPTION_PRESETS,
  MAX_X,
  MIN_X,
  captionConfig,
  captionGeometry,
} from '../captions.js'
const positions = [
  { value: 'top_left', label: 'Top left' },
  { value: 'top_right', label: 'Top right' },
  { value: 'bottom_left', label: 'Bottom left' },
  { value: 'bottom_right', label: 'Bottom right' },
]

const geminiModels = [
  { value: 'gemini-3.8-flash-tts', label: 'Final', hint: 'flash' },
  { value: 'gemini-3.8-flash-lite-tts', label: 'Draft', hint: 'flash-lite' },
]

const geminiVoices = [
  ['Zephyr', 'Bright'],
  ['Puck', 'Upbeat'],
  ['Charon', 'Informative'],
  ['Kore', 'Firm'],
  ['Fenrir', 'Excitable'],
  ['Leda', 'Youthful'],
  ['Orus', 'Firm'],
  ['Aoede', 'Breezy'],
  ['Callirrhoe', 'Easy-going'],
  ['Autonoe', 'Bright'],
  ['Enceladus', 'Breathy'],
  ['Iapetus', 'Clear'],
  ['Umbriel', 'Easy-going'],
  ['Algieba', 'Smooth'],
  ['Despina', 'Smooth'],
  ['Erinome', 'Clear'],
  ['Algenib', 'Gravelly'],
  ['Rasalgethi', 'Informative'],
  ['Laomedeia', 'Upbeat'],
  ['Achernar', 'Soft'],
  ['Alnilam', 'Firm'],
  ['Schedar', 'Even'],
  ['Gacrux', 'Mature'],
  ['Pulcherrima', 'Forward'],
  ['Achird', 'Friendly'],
  ['Zubenelgenubi', 'Casual'],
  ['Vindemiatrix', 'Gentle'],
  ['Sadachbia', 'Lively'],
  ['Sadaltager', 'Knowledgeable'],
  ['Sulafat', 'Warm'],
  ['bn-in-assistant-1', 'Digital Assistant 1 · bn-IN'],
  ['bn-in-podcaster-1', 'Podcaster 1 · bn-IN'],
]

const engineLabels = {
  'edge-tts': 'Edge TTS',
  elevenlabs: 'ElevenLabs',
  'gemini-tts': 'Gemini TTS',
}

const elevenlabsModels = [
  { value: 'eleven_v3', label: 'Eleven v3 — Bengali supported' },
  { value: 'eleven_multilingual_v2', label: 'Multilingual v2 — no Bengali' },
  { value: 'eleven_flash_v2_5', label: 'Flash v2.5 — no Bengali' },
]

const edgeVoices = [
  { value: 'bn-BD-NabanitaNeural', label: 'Nabanita — bn-BD (Female)' },
  { value: 'bn-BD-PradeepNeural', label: 'Pradeep — bn-BD (Male)' },
  { value: 'bn-IN-BashkarNeural', label: 'Bashkar — bn-IN (Male)' },
  { value: 'bn-IN-TanishaaNeural', label: 'Tanishaa — bn-IN (Female)' },
]

const DEFAULT_EDGE_VOICE = 'bn-BD-NabanitaNeural'
const GEMINI_PREVIEW_MODEL = 'gemini-3.8-flash-lite-tts'

const acceptFor = {
  background: 'image/png,image/jpeg,image/webp',
  music: '.mp3,audio/mpeg',
  overlay: '.mp4,.webm,.mov,video/mp4,video/webm,video/quicktime',
}

function fillPct(value, min, max) {
  const pct = ((Number(value) - min) / (max - min)) * 100
  const clamped = Math.min(100, Math.max(0, pct))
  // The slider track paints its fill width from this CSS variable.
  return { '--fill': `${clamped}%` }
}

function Select({ id, value, onChange, children, className = '' }) {
  return (
    <span className={`select-wrap ${className}`}>
      <select id={id} value={value} onChange={onChange} className="field-select">
        {children}
      </select>
      <ChevronDown className="select-chevron h-3.5 w-3.5" />
    </span>
  )
}

function Group({ id, title, icon: Icon, summary, open, onToggle, children }) {
  return (
    <section className={`group ${open ? 'open' : ''}`}>
      <button
        type="button"
        className={`group-head ${!open && summary ? '' : 'no-summary'}`}
        onClick={() => onToggle(id)}
        aria-expanded={open}
      >
        <Icon className="h-3.5 w-3.5 shrink-0" />
        <span className="group-title">{title}</span>
        {!open && summary && <span className="group-summary">{summary}</span>}
        <ChevronDown className="group-chevron h-3.5 w-3.5" />
      </button>
      {open && <div className="group-body">{children}</div>}
    </section>
  )
}

export default function SidebarControls({
  settings,
  selected,
  topic,
  scriptOptions = { tone: 'auto', lineCount: 'auto', audience: '' },
  assets,
  fonts = { bengali: [], urdu: [] },
  captionTab = 'bengali',
  busy = null,
  uploading = null,
  health = null,
  effectCatalog = FALLBACK_BACKGROUND_EFFECTS,
  captionAnimations = FALLBACK_CAPTION_ANIMATIONS,
  resolvedBackgroundEffect = 'slow_push',
  scriptMood = '',
  openSection = 'concept',
  onOpenSectionChange,
  onTopicChange,
  onScriptOptionsChange,
  onSettingsChange,
  onQuotaChange,
  onSelectedChange,
  onCaptionTabChange,
  onCaptionChange,
  onGenerateScript,
  onUpload,
}) {
  const bgInput = useRef(null)
  const musicInput = useRef(null)
  const overlayInput = useRef(null)
  const previewAudioRef = useRef(null)

  const [elevenVoices, setElevenVoices] = useState([])
  const [elevenLoading, setElevenLoading] = useState(false)
  const [elevenError, setElevenError] = useState('')
  const [elevenReload, setElevenReload] = useState(0)
  const [elevenCustom, setElevenCustom] = useState(false)
  const [previewBusy, setPreviewBusy] = useState(null)
  const [previewPlaying, setPreviewPlaying] = useState(null)
  const [previewError, setPreviewError] = useState('')
  const [previewNote, setPreviewNote] = useState('')
  const [conceptBusy, setConceptBusy] = useState(false)
  const [conceptError, setConceptError] = useState('')

  useEffect(() => {
    if (settings.tts_engine !== 'elevenlabs' || !health?.has_elevenlabs_key) return
    let cancelled = false
    setElevenLoading(true)
    setElevenError('')
    fetch('/api/voices/elevenlabs')
      .then(async (res) => {
        const data = await res.json().catch(() => null)
        if (!res.ok) throw new Error(data?.detail || `HTTP ${res.status}`)
        return data
      })
      .then((data) => {
        if (!cancelled) setElevenVoices(data?.voices || [])
      })
      .catch((err) => {
        if (!cancelled) setElevenError(err.message)
      })
      .finally(() => {
        if (!cancelled) setElevenLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [settings.tts_engine, health?.has_elevenlabs_key, elevenReload])

  useEffect(() => {
    return () => {
      if (previewAudioRef.current) previewAudioRef.current.pause()
    }
  }, [])

  const hasLlmKey = health?.has_gemini_key || health?.has_openai_key
  const activeLang = captionTab === 'urdu' ? 'urdu' : 'bengali'
  const activeCaption = captionConfig(settings, activeLang)
  const activeGeo = captionGeometry(activeCaption)
  const activeFonts = fonts?.[activeLang]?.length
    ? fonts[activeLang]
    : [{ name: activeCaption.font, label: activeCaption.font }]
  const animationCatalog = captionAnimations?.length
    ? captionAnimations
    : FALLBACK_CAPTION_ANIMATIONS
  const activeAnimation = findCaptionAnimation(
    animationCatalog,
    activeCaption.anim_preset,
  )

  const conceptSummary = topic.trim() ? topic.trim() : 'No topic yet'
  const voiceSummary = `${engineLabels[settings.tts_engine] || settings.tts_engine}${
    settings.voice ? ` · ${settings.voice}` : ''
  }`
  const captionsSummary = `Bangla${
    settings.urdu_show !== false ? ' + Urdu' : ''
  } · ${findCaptionAnimation(animationCatalog, activeCaption.anim_preset).label}`
  const bgEffectCatalog = effectCatalog?.length
    ? effectCatalog
    : FALLBACK_BACKGROUND_EFFECTS
  const selectedBgEffect = bgEffectCatalog.find(
    (item) => item.id === (settings.bg_effect || 'auto'),
  )
  const bgEffectIntensity = Number(settings.bg_effect_intensity) || 1
  const backgroundSummary = `${
    selected.background ? 'Image' : 'Gradient'
  }${selected.background && settings.bg_effect !== 'off' ? ' + motion' : ''}${
    selected.music ? ' + music' : ''
  }`
  const watermarkSummary = settings.watermark_text?.trim()
    ? settings.watermark_text
    : 'No watermark'

  function toggleSection(id) {
    onOpenSectionChange?.(openSection === id ? null : id)
  }

  function setCaption(key, value) {
    onCaptionChange?.(activeLang, { [key]: value })
  }

  function chooseCaptionAnimation(preset) {
    onCaptionChange?.(activeLang, {
      anim_preset: preset.id,
      fade_ms: Number(preset.default_duration_ms) || 300,
      anim_intensity: Number(preset.default_intensity ?? 0.6),
      anim_exit: !!preset.supports_exit,
    })
  }

  function applyAnimationToBoth() {
    const patch = {
      anim_preset: activeCaption.anim_preset,
      fade_ms: activeCaption.fade_ms,
      anim_intensity: activeCaption.anim_intensity,
      anim_exit: activeCaption.anim_exit,
    }
    onCaptionChange?.('bengali', patch)
    onCaptionChange?.('urdu', patch)
  }

  function setCaptionPosition(xPx, yPx) {
    const x = Math.min(Math.max(Number(xPx) || 0, MIN_X), MAX_X)
    const y = Math.min(Math.max(Number(yPx) || 0, 0), CANVAS_H)
    onCaptionChange?.(activeLang, { x: x / CANVAS_W, y: y / CANVAS_H })
  }

  function resetCaption() {
    onCaptionChange?.(activeLang, { ...CAPTION_DEFAULTS[activeLang] })
  }

  function centerCaption() {
    onCaptionChange?.(activeLang, { x: 0.5, y: 0.5 })
  }

  function trigger(input) {
    input?.current?.click()
  }

  async function generateRandomConcept() {
    if (conceptBusy) return
    setConceptBusy(true)
    setConceptError('')
    try {
      const res = await fetch('/api/concept/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: settings.provider,
          tone: scriptOptions.tone === 'auto' ? '' : scriptOptions.tone,
          audience: scriptOptions.audience.trim(),
          avoid: topic.trim(),
        }),
      })
      const data = await res.json().catch(() => null)
      if (!res.ok) throw new Error(data?.detail || `HTTP ${res.status}`)
      const nextTopic = (data?.topic || '').trim()
      if (!nextTopic) throw new Error('The model returned an empty concept.')
      onTopicChange?.(nextTopic)
    } catch (err) {
      setConceptError(err?.message || 'Could not generate a concept.')
    } finally {
      setConceptBusy(false)
    }
  }

  function onFile(kind, event) {
    const file = event.target.files?.[0]
    if (file) onUpload({ kind, file })
    event.target.value = ''
  }

  function changeEngine(value) {
    stopPreview()
    onSettingsChange('tts_engine', value)
    const geminiNames = geminiVoices.map(([name]) => name)
    const current = settings.voice || ''
    if (value === 'gemini-tts' && current && !geminiNames.includes(current)) {
      onSettingsChange('voice', '')
    } else if (value !== 'gemini-tts' && geminiNames.includes(current)) {
      onSettingsChange('voice', '')
    }
  }

  function stopPreview() {
    if (previewAudioRef.current) {
      previewAudioRef.current.pause()
      previewAudioRef.current = null
    }
    setPreviewPlaying(null)
  }

  function playPreviewUrl(url, key) {
    stopPreview()
    setPreviewError('')
    if (!url) {
      setPreviewError('No preview audio is available for this voice.')
      return
    }
    const audio = new Audio(url)
    previewAudioRef.current = audio
    setPreviewPlaying(key)
    audio.onended = () => {
      if (previewAudioRef.current === audio) {
        previewAudioRef.current = null
        setPreviewPlaying(null)
      }
    }
    audio.onerror = () => {
      if (previewAudioRef.current === audio) {
        previewAudioRef.current = null
        setPreviewPlaying(null)
        setPreviewError('Could not play the preview audio.')
      }
    }
    audio.play().catch((err) => {
      setPreviewError(`Could not play the preview audio: ${err?.message || err}`)
      setPreviewPlaying(null)
    })
  }

  function previewElevenlabsVoice() {
    const selected = elevenVoices.find((v) => v.voice_id === settings.voice)
    if (!selected?.preview_url) {
      setPreviewError('This voice has no preview URL. Pick a listed voice.')
      return
    }
    setPreviewNote('')
    playPreviewUrl(selected.preview_url, `elevenlabs:${selected.voice_id}`)
  }

  function previewGeminiVoice() {
    const voice = settings.voice || health?.gemini_tts_voice || 'Sulafat'
    const key = `gemini:${voice}`
    if (previewBusy) return
    setPreviewBusy(key)
    setPreviewError('')
    setPreviewNote('')
    fetch('/api/voices/gemini/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ voice }),
    })
      .then(async (res) => {
        const data = await res.json().catch(() => null)
        if (!res.ok) throw new Error(data?.detail || `HTTP ${res.status}`)
        return data
      })
      .then((data) => {
        if (data.quota) onQuotaChange?.(data.quota)
        setPreviewNote(
          data.cached
            ? 'Cached preview played — no quota used.'
            : "New preview generated — used 1 of today's Draft requests.",
        )
        playPreviewUrl(data.audio_url, key)
      })
      .catch((err) => setPreviewError(err.message))
      .finally(() => setPreviewBusy(null))
  }

  function previewEdgeVoice() {
    const voice = settings.voice || DEFAULT_EDGE_VOICE
    const key = `edge:${voice}`
    if (previewBusy) return
    setPreviewBusy(key)
    setPreviewError('')
    setPreviewNote('')
    fetch('/api/voices/edge/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ voice }),
    })
      .then(async (res) => {
        const data = await res.json().catch(() => null)
        if (!res.ok) throw new Error(data?.detail || `HTTP ${res.status}`)
        return data
      })
      .then((data) => {
        setPreviewNote(
          data.cached
            ? 'Cached preview played — no new request.'
            : 'Preview generated and cached permanently.',
        )
        playPreviewUrl(data.audio_url, key)
      })
      .catch((err) => setPreviewError(err.message))
      .finally(() => setPreviewBusy(null))
  }

  const elevenIsListed = elevenVoices.some((v) => v.voice_id === settings.voice)
  const elevenIsCustom = elevenCustom || (!!settings.voice && !elevenIsListed)
  const elevenValue = elevenIsCustom ? '__custom__' : settings.voice || ''
  const elevenSelected = elevenVoices.find((v) => v.voice_id === settings.voice)
  const elevenModelSupportsBengali =
    settings.elevenlabs_model !== 'eleven_multilingual_v2' &&
    settings.elevenlabs_model !== 'eleven_flash_v2_5'
  const edgeList =
    edgeVoices.some((v) => v.value === settings.voice) || !settings.voice
      ? edgeVoices
      : [...edgeVoices, { value: settings.voice, label: `${settings.voice} (saved)` }]
  const geminiDraftQuota = health?.quota?.models?.[GEMINI_PREVIEW_MODEL]
  const geminiDraftUsed = geminiDraftQuota?.used ?? 0
  const geminiDraftLimit = health?.quota?.limit ?? 10

  return (
    <aside className="sidebar-controls panel sidebar">
      <div className="panel-head">
        <span className="head-title">
          <Wand2 className="h-3.5 w-3.5 shrink-0" />
          Controls
        </span>
        <span className="head-note">One group open at a time</span>
      </div>

      <div className="panel-scroll sidebar-body min-h-0 flex-1">
        {/* Concept */}
        <Group
          id="concept"
          title="Concept"
          icon={Wand2}
          summary={conceptSummary}
          open={openSection === 'concept'}
          onToggle={toggleSection}
        >
          <div className="field">
            <div className="field-head">
              <label className="field-label" htmlFor="topic">
                Topic or mood
              </label>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={generateRandomConcept}
                disabled={conceptBusy || (health && !hasLlmKey)}
                aria-label="Generate random concept"
                title={
                  health && !hasLlmKey
                    ? 'Add a Gemini or OpenAI API key to generate concepts'
                    : 'Generate a random concept with the AI model'
                }
              >
                {conceptBusy ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Dices className="h-3.5 w-3.5" />
                )}
              </button>
            </div>
            <textarea
              id="topic"
              value={topic}
              onChange={(e) => onTopicChange(e.target.value)}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                  e.preventDefault()
                  onGenerateScript?.()
                }
              }}
              rows="2"
              className="field-input resize-none"
              placeholder="e.g. একাকীত্ব ও রাতের নীরবতা"
            ></textarea>
            {conceptError && (
              <p className="notice">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{conceptError}</span>
              </p>
            )}
            <p className="hint">
              Use the <strong>dice button</strong> for an AI idea, then{' '}
              <strong>Generate Script</strong> in the top bar to write the script.
            </p>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="provider">
              LLM provider
            </label>
            <Select
              id="provider"
              value={settings.provider}
              onChange={(e) => onSettingsChange('provider', e.target.value)}
            >
              <option value="auto">Auto (Gemini first, then OpenAI)</option>
              <option value="gemini">Gemini</option>
              <option value="openai">OpenAI / compatible</option>
            </Select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="script-tone">
              Tone
            </label>
            <Select
              id="script-tone"
              value={scriptOptions.tone}
              onChange={(e) => onScriptOptionsChange?.('tone', e.target.value)}
            >
              <option value="auto">Auto (match the topic)</option>
              <option value="emotional">Emotional</option>
              <option value="romantic">Romantic</option>
              <option value="motivational">Motivational</option>
              <option value="reflective">Reflective</option>
              <option value="spiritual">Spiritual</option>
              <option value="melancholic">Melancholic</option>
              <option value="playful">Playful</option>
            </Select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="field">
              <label className="field-label" htmlFor="script-lines">
                Lines
              </label>
              <Select
                id="script-lines"
                value={scriptOptions.lineCount}
                onChange={(e) => onScriptOptionsChange?.('lineCount', e.target.value)}
              >
                <option value="auto">Auto (6–8)</option>
                {[4, 5, 6, 7, 8, 9, 10].map((n) => (
                  <option key={n} value={String(n)}>
                    {n} lines
                  </option>
                ))}
              </Select>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="script-audience">
                Audience
              </label>
              <input
                id="script-audience"
                type="text"
                value={scriptOptions.audience}
                onChange={(e) => onScriptOptionsChange?.('audience', e.target.value)}
                maxLength={200}
                className="field-input"
                placeholder="e.g. students"
              />
            </div>
          </div>

          {health && !hasLlmKey && (
            <p className="notice">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>
                No LLM key found in <code>.env</code>. Add <code>GEMINI_API_KEY</code> or{' '}
                <code>OPENAI_API_KEY</code>, or write lines manually on the right.
              </span>
            </p>
          )}
        </Group>

        {/* Voice */}
        <Group
          id="voice"
          title="Voice"
          icon={Mic2}
          summary={voiceSummary}
          open={openSection === 'voice'}
          onToggle={toggleSection}
        >
          <div className="field">
            <label className="field-label" htmlFor="tts">
              TTS provider
            </label>
            <Select
              id="tts"
              value={settings.tts_engine}
              onChange={(e) => changeEngine(e.target.value)}
            >
              <option value="edge-tts">Edge TTS — free, Bengali neural voice</option>
              <option value="elevenlabs">ElevenLabs — needs API key</option>
              <option value="gemini-tts">Gemini TTS — emotional, style per line</option>
            </Select>
          </div>

          {settings.tts_engine === 'gemini-tts' && (
            <div className="space-y-2">
              <label className="field-label !mb-0" htmlFor="ttsModel">
                Gemini model — free tier 10 requests/day each
              </label>
              <div className="grid grid-cols-2 gap-2" id="ttsModel">
                {geminiModels.map((model) => {
                  const quota = health?.quota?.models?.[model.value]
                  const used = quota?.used ?? 0
                  const limit = health?.quota?.limit ?? 10
                  const isActive = settings.tts_model === model.value
                  return (
                    <button
                      key={model.value}
                      type="button"
                      onClick={() => onSettingsChange('tts_model', model.value)}
                      className={`choice-card ${isActive ? 'is-active' : ''}`}
                      title={model.value}
                    >
                      <span className="block text-[11.5px] font-bold">{model.label}</span>
                      <span className="block text-[10px] text-fg-3">{model.hint}</span>
                      <span
                        className={`mt-1 block font-mono text-[10px] ${
                          used >= limit
                            ? 'text-danger'
                            : used >= limit - 2
                              ? 'text-accent-text'
                              : 'text-fg-3'
                        }`}
                      >
                        today {used}/{limit}
                      </span>
                    </button>
                  )
                })}
              </div>
              {health?.quota?.reset_at && (
                <p className="hint">
                  Counts reset at midnight Pacific (
                  {new Date(health.quota.reset_at).toLocaleTimeString([], {
                    hour: '2-digit',
                    minute: '2-digit',
                  })}{' '}
                  your time). Cached scripts cost nothing. Nothing switches models automatically on
                  a 429.
                </p>
              )}
            </div>
          )}

          {settings.tts_engine === 'elevenlabs' && (
            <div className="field">
              <label className="field-label" htmlFor="elevenModel">
                ElevenLabs model
              </label>
              <Select
                id="elevenModel"
                value={settings.elevenlabs_model || 'eleven_v3'}
                onChange={(e) => onSettingsChange('elevenlabs_model', e.target.value)}
              >
                {elevenlabsModels.map((model) => (
                  <option key={model.value} value={model.value}>
                    {model.label}
                  </option>
                ))}
              </Select>
              {!elevenModelSupportsBengali && (
                <p className="text-[11.5px] leading-relaxed text-accent-text">
                  This model does not support Bengali. Choose Eleven v3 for Bangla.
                </p>
              )}
              {health && !health.has_elevenlabs_key && (
                <p className="text-[11.5px] leading-relaxed text-accent-text">
                  No ELEVENLABS_API_KEY found in .env.
                </p>
              )}
            </div>
          )}

          <div className="field">
            <div className="flex items-center justify-between gap-2">
              <label className="field-label !mb-0" htmlFor="voice">
                Voice
              </label>
              {settings.tts_engine === 'gemini-tts' && (
                <button
                  type="button"
                  onClick={previewGeminiVoice}
                  disabled={
                    previewBusy ===
                    `gemini:${settings.voice || health?.gemini_tts_voice || 'Sulafat'}`
                  }
                  className="btn btn-secondary btn-sm"
                  title="Generate/play a cached short Bangla preview"
                >
                  {previewBusy?.startsWith('gemini:') ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Play className="h-3 w-3" />
                  )}
                  Preview
                </button>
              )}
              {settings.tts_engine === 'elevenlabs' && (
                <button
                  type="button"
                  onClick={previewElevenlabsVoice}
                  disabled={!elevenSelected?.preview_url}
                  className="btn btn-secondary btn-sm"
                  title="Play the voice's preview_url without generating speech"
                >
                  {previewPlaying === `elevenlabs:${elevenSelected?.voice_id}` ? (
                    <Waves className="h-3 w-3" />
                  ) : (
                    <Play className="h-3 w-3" />
                  )}
                  Preview
                </button>
              )}
              {settings.tts_engine !== 'gemini-tts' && settings.tts_engine !== 'elevenlabs' && (
                <button
                  type="button"
                  onClick={previewEdgeVoice}
                  disabled={previewBusy === `edge:${settings.voice || DEFAULT_EDGE_VOICE}`}
                  className="btn btn-secondary btn-sm"
                  title="Generate/play a cached short Bangla preview"
                >
                  {previewBusy?.startsWith('edge:') ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Play className="h-3 w-3" />
                  )}
                  Preview
                </button>
              )}
            </div>

            {settings.tts_engine === 'gemini-tts' ? (
              <>
                <Select
                  id="voice"
                  value={settings.voice}
                  onChange={(e) => onSettingsChange('voice', e.target.value)}
                  className="mt-1.5"
                >
                  <option value="">Default — {health?.gemini_tts_voice || 'Sulafat'}</option>
                  {geminiVoices.map(([name, mood]) => (
                    <option key={name} value={name}>
                      {name} — {mood}
                    </option>
                  ))}
                </Select>
                <p className="hint">
                  Preview plays one short fixed Bangla sentence using Draft. A new voice preview
                  uses 1 of today&apos;s Draft quota (today {geminiDraftUsed}/{geminiDraftLimit});
                  cached previews are free.
                </p>
              </>
            ) : settings.tts_engine === 'elevenlabs' ? (
              <>
                <Select
                  id="voice"
                  value={elevenValue}
                  onChange={(e) => {
                    const value = e.target.value
                    if (value === '__custom__') {
                      setElevenCustom(true)
                    } else {
                      setElevenCustom(false)
                      onSettingsChange('voice', value)
                    }
                  }}
                  className="mt-1.5"
                >
                  <option value="">Select a voice…</option>
                  {elevenLoading && <option value="">Loading voices…</option>}
                  {elevenVoices.map((voice) => (
                    <option key={voice.voice_id} value={voice.voice_id}>
                      {voice.name}
                      {voice.category ? ` — ${voice.category}` : ''}
                    </option>
                  ))}
                  <option value="__custom__">Custom voice ID…</option>
                </Select>
                {elevenIsCustom && (
                  <input
                    id="voiceCustom"
                    value={settings.voice}
                    onChange={(e) => onSettingsChange('voice', e.target.value)}
                    className="field-input mt-1.5"
                    placeholder="Paste an ElevenLabs voice ID"
                  />
                )}
                {elevenError && (
                  <p className="notice mt-2">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span className="min-w-0 flex-1">{elevenError}</span>
                    <button
                      type="button"
                      onClick={() => setElevenReload((n) => n + 1)}
                      className="shrink-0 font-semibold text-accent-text underline-offset-2 hover:underline"
                    >
                      Retry
                    </button>
                  </p>
                )}
                <p className="hint">
                  Voices load live from ElevenLabs (default voices may change). Preview plays
                  preview_url only; nothing is generated.
                </p>
              </>
            ) : (
              <>
                <Select
                  id="voice"
                  value={settings.voice || DEFAULT_EDGE_VOICE}
                  onChange={(e) => onSettingsChange('voice', e.target.value)}
                  className="mt-1.5"
                >
                  {edgeList.map((voice) => (
                    <option key={voice.value} value={voice.value}>
                      {voice.label}
                    </option>
                  ))}
                </Select>
                <p className="hint">
                  All bn-BD and bn-IN Edge voices. Previews are generated once and cached.
                </p>
              </>
            )}
            {(previewNote || previewError) && (
              <p
                className={`text-[11.5px] leading-relaxed ${
                  previewError ? 'text-danger' : 'text-fg-3'
                }`}
              >
                {previewError || previewNote}
              </p>
            )}
          </div>

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="voiceVol">
                <Volume2 className="h-3 w-3" />
                Voice volume
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {Number(settings.voice_volume).toFixed(2)}
              </span>
            </div>
            <input
              id="voiceVol"
              value={settings.voice_volume}
              onChange={(e) => onSettingsChange('voice_volume', Number(e.target.value))}
              type="range"
              min="0"
              max="2"
              step="0.05"
              className="range"
              style={fillPct(settings.voice_volume, 0, 2)}
            />
          </div>
        </Group>

        {/* Captions */}
        <Group
          id="captions"
          title="Captions"
          icon={Captions}
          summary={captionsSummary}
          open={openSection === 'captions'}
          onToggle={toggleSection}
        >
          <div className="segmented">
            {[
              ['bengali', 'Bangla'],
              ['urdu', 'Urdu'],
            ].map(([lang, label]) => {
              const isActive = activeLang === lang
              const shown = settings[`${lang}_show`] !== false
              return (
                <button
                  key={lang}
                  type="button"
                  onClick={() => onCaptionTabChange?.(lang)}
                  className={`segmented-btn ${isActive ? 'is-active' : ''}`}
                >
                  {label}
                  {!shown && <span className="text-[9.5px] font-medium text-fg-3">hidden</span>}
                </button>
              )
            })}
          </div>

          <label className="toggle-row">
            <span>Show {activeLang === 'urdu' ? 'Urdu' : 'Bangla'} caption</span>
            <input
              type="checkbox"
              checked={activeCaption.show}
              onChange={(e) => setCaption('show', e.target.checked)}
              className="checkbox"
            />
          </label>

          <div className="field">
            <label className="field-label" htmlFor="capFont">
              <Type className="h-3 w-3" />
              Font (bundled for libass)
            </label>
            <Select
              id="capFont"
              value={activeCaption.font}
              onChange={(e) => setCaption('font', e.target.value)}
            >
              {activeFonts.map((font) => (
                <option key={font.name} value={font.name}>
                  {font.label || font.name}
                </option>
              ))}
            </Select>
          </div>

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capSize">
                Size
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {Math.round(activeCaption.size)} px
              </span>
            </div>
            <input
              id="capSize"
              value={activeCaption.size}
              onChange={(e) => setCaption('size', Number(e.target.value))}
              type="range"
              min="12"
              max="160"
              step="1"
              className="range"
              style={fillPct(activeCaption.size, 12, 160)}
            />
          </div>

          <div className="field">
            <span className="field-label">Style presets</span>
            <div className="grid grid-cols-2 gap-1.5">
              {CAPTION_PRESETS.map((preset) => (
                <button
                  key={preset.name}
                  type="button"
                  onClick={() => onCaptionChange?.(activeLang, preset.patch)}
                  className="preset-btn"
                >
                  {preset.name}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="field">
              <label className="field-label" htmlFor="capColor">
                Text color
              </label>
              <div className="color-field">
                <input
                  id="capColor"
                  type="color"
                  value={activeCaption.color}
                  onChange={(e) => setCaption('color', e.target.value.toUpperCase())}
                />
                <span className="font-mono text-[10px] text-fg-3">
                  {activeCaption.color}
                </span>
              </div>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="capOutlineColor">
                Outline color
              </label>
              <div className="color-field">
                <input
                  id="capOutlineColor"
                  type="color"
                  value={activeCaption.outline_color}
                  onChange={(e) => setCaption('outline_color', e.target.value.toUpperCase())}
                />
                <span className="font-mono text-[10px] text-fg-3">
                  {activeCaption.outline_color}
                </span>
              </div>
            </div>
          </div>

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capOutline">
                Outline width
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {Number(activeCaption.outline_width).toFixed(1)} px
              </span>
            </div>
            <input
              id="capOutline"
              value={activeCaption.outline_width}
              onChange={(e) => setCaption('outline_width', Number(e.target.value))}
              type="range"
              min="0"
              max="12"
              step="0.1"
              className="range"
              style={fillPct(activeCaption.outline_width, 0, 12)}
            />
          </div>

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capShadow">
                Shadow
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {Number(activeCaption.shadow).toFixed(1)} px
              </span>
            </div>
            <input
              id="capShadow"
              value={activeCaption.shadow}
              onChange={(e) => setCaption('shadow', Number(e.target.value))}
              type="range"
              min="0"
              max="12"
              step="0.1"
              className="range"
              style={fillPct(activeCaption.shadow, 0, 12)}
            />
          </div>

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capOpacity">
                Opacity
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {Math.round(Number(activeCaption.opacity) * 100)}%
              </span>
            </div>
            <input
              id="capOpacity"
              value={activeCaption.opacity}
              onChange={(e) => setCaption('opacity', Number(e.target.value))}
              type="range"
              min="0"
              max="1"
              step="0.01"
              className="range"
              style={fillPct(activeCaption.opacity, 0, 1)}
            />
          </div>

          <div className="subpanel space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="field-label !mb-0">
                Position <span className="text-[10.5px] font-normal text-fg-3">(1080×1920)</span>
              </span>
              <div className="flex gap-1">
                <button
                  type="button"
                  className="btn btn-ghost btn-sm !px-2"
                  onClick={centerCaption}
                >
                  Center
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm !px-2"
                  onClick={resetCaption}
                >
                  Reset
                </button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="flex items-center gap-1.5 text-[11px] text-fg-3">
                X
                <input
                  type="number"
                  min={MIN_X}
                  max={MAX_X}
                  step="1"
                  value={Math.round(activeGeo.x)}
                  onChange={(e) => setCaptionPosition(e.target.value, activeGeo.y)}
                  className="field-input !h-8 !px-2 !text-[11px]"
                />
              </label>
              <label className="flex items-center gap-1.5 text-[11px] text-fg-3">
                Y
                <input
                  type="number"
                  min="0"
                  max={CANVAS_H}
                  step="1"
                  value={Math.round(activeGeo.y)}
                  onChange={(e) => setCaptionPosition(activeGeo.x, e.target.value)}
                  className="field-input !h-8 !px-2 !text-[11px]"
                />
              </label>
            </div>
            <p className="text-[11px] leading-relaxed text-fg-3">
              Drag the caption directly on the preview, or type canvas coordinates above.
            </p>
          </div>

          <div className="subpanel space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="field-label !mb-0">Text animation</span>
              <button
                type="button"
                className="btn btn-ghost btn-sm !px-2"
                onClick={applyAnimationToBoth}
              >
                Apply to both
              </button>
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              {animationCatalog.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  title={preset.description}
                  onClick={() => chooseCaptionAnimation(preset)}
                  className={`preset-btn ${
                    activeAnimation.id === preset.id ? 'is-active' : ''
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
            <p className="text-[11px] leading-relaxed text-fg-3">
              {activeAnimation.description}
            </p>
          </div>

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capFade">
                Animation duration
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {activeAnimation.id === 'none' ? '—' : `${activeCaption.fade_ms} ms`}
              </span>
            </div>
            <input
              id="capFade"
              value={activeCaption.fade_ms}
              disabled={activeAnimation.id === 'none'}
              onChange={(e) => setCaption('fade_ms', Number(e.target.value))}
              type="range"
              min="0"
              max="1500"
              step="20"
              className="range"
              style={fillPct(activeCaption.fade_ms, 0, 1500)}
            />
          </div>

          {activeAnimation.id !== 'none' && activeAnimation.id !== 'fade' && (
            <div className="field">
              <div className="flex items-center justify-between">
                <label className="field-label !mb-0" htmlFor="capAnimIntensity">
                  Motion intensity
                </label>
                <span className="font-mono text-[11px] text-accent-text">
                  {Math.round(Number(activeCaption.anim_intensity) * 100)}%
                </span>
              </div>
              <input
                id="capAnimIntensity"
                value={activeCaption.anim_intensity}
                onChange={(e) =>
                  setCaption('anim_intensity', Number(e.target.value))
                }
                type="range"
                min="0"
                max="1"
                step="0.05"
                className="range"
                style={fillPct(activeCaption.anim_intensity, 0, 1)}
              />
            </div>
          )}

          {activeAnimation.supports_exit && activeAnimation.id !== 'none' && (
            <label className="toggle-row">
              <span>Animate exit</span>
              <input
                type="checkbox"
                checked={activeCaption.anim_exit !== false}
                onChange={(e) => setCaption('anim_exit', e.target.checked)}
                className="checkbox"
              />
            </label>
          )}
        </Group>

        {/* Background & Music */}
        <Group
          id="background"
          title="Background & Music"
          icon={ImageIcon}
          summary={backgroundSummary}
          open={openSection === 'background'}
          onToggle={toggleSection}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="section-title">
              <ImageIcon className="h-3.5 w-3.5" />
              <span>Background</span>
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={uploading === 'background'}
              onClick={() => trigger(bgInput)}
            >
              {uploading === 'background' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Upload className="h-3.5 w-3.5" />
              )}
              Upload
            </button>
            <input
              ref={bgInput}
              type="file"
              className="hidden"
              accept={acceptFor.background}
              onChange={(e) => onFile('background', e)}
            />
          </div>

          <div className="thumb-grid">
            <button
              type="button"
              className={`thumb thumb-none ${!selected.background ? 'is-selected' : ''}`}
              title="No background image (moody gradient)"
              onClick={() => onSelectedChange('background', null)}
            >
              <Ban className="h-4 w-4" />
              <span className="absolute bottom-1 text-[9px] font-semibold">None</span>
            </button>

            {assets.background.map((asset) => (
              <button
                key={asset.name}
                type="button"
                className={`thumb ${selected.background === asset.name ? 'is-selected' : ''}`}
                title={asset.name}
                onClick={() => onSelectedChange('background', asset.name)}
              >
                <img
                  src={asset.url}
                  alt={asset.name}
                  className="h-full w-full object-cover"
                  loading="lazy"
                />
                {selected.background === asset.name && (
                  <span className="thumb-check">
                    <Check className="h-2.5 w-2.5" strokeWidth={3.5} />
                  </span>
                )}
              </button>
            ))}
          </div>

          {!assets.background.length && (
            <p className="hint">
              No background images yet. Upload a JPG, PNG or WebP (9:16 works best).
            </p>
          )}

          <div className="h-px bg-line-soft"></div>

          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="section-title">
                <Wand2 className="h-3.5 w-3.5" />
                <span>Background Motion</span>
              </div>
              {selected.background && settings.bg_effect !== 'off' && (
                <span className="font-mono text-[11px] text-accent-text">
                  {bgEffectIntensity.toFixed(2)}×
                </span>
              )}
            </div>

            {selected.background ? (
              <>
                <div className="field !mb-0">
                  <label className="field-label" htmlFor="bgEffect">
                    Motion preset
                  </label>
                  <Select
                    id="bgEffect"
                    value={settings.bg_effect || 'auto'}
                    onChange={(e) => onSettingsChange('bg_effect', e.target.value)}
                  >
                    {bgEffectCatalog.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.label}
                      </option>
                    ))}
                  </Select>
                </div>

                <p className="hint !mt-1.5">
                  {selectedBgEffect?.description || 'Choose how the background camera moves.'}
                </p>

                {settings.bg_effect === 'auto' && (
                  <p className="hint !mt-1.5">
                    Auto → <strong>{effectLabel(resolvedBackgroundEffect, bgEffectCatalog)}</strong>
                    {scriptMood ? ` · mood: ${scriptMood}` : ' · default (no script mood yet)'}
                  </p>
                )}

                {settings.bg_effect !== 'off' && (
                  <div className="field !mb-0">
                    <div className="flex items-center justify-between">
                      <label className="field-label !mb-0" htmlFor="bgEffectIntensity">
                        Motion intensity
                      </label>
                    </div>
                    <input
                      id="bgEffectIntensity"
                      value={bgEffectIntensity}
                      onChange={(e) =>
                        onSettingsChange('bg_effect_intensity', Number(e.target.value))
                      }
                      type="range"
                      min="0.5"
                      max="1.5"
                      step="0.05"
                      className="range"
                      style={fillPct(bgEffectIntensity, 0.5, 1.5)}
                    />
                  </div>
                )}
              </>
            ) : (
              <p className="hint">
                Pick a background image to enable cinematic motion.
              </p>
            )}
          </div>

          <div className="h-px bg-line-soft"></div>

          <div className="flex items-center justify-between gap-2">
            <div className="section-title">
              <Music2 className="h-3.5 w-3.5" />
              <span>Background Music</span>
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={uploading === 'music'}
              onClick={() => trigger(musicInput)}
            >
              {uploading === 'music' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Upload className="h-3.5 w-3.5" />
              )}
              Upload
            </button>
            <input
              ref={musicInput}
              type="file"
              className="hidden"
              accept={acceptFor.music}
              onChange={(e) => onFile('music', e)}
            />
          </div>

          <Select
            value={selected.music ?? ''}
            onChange={(e) => onSelectedChange('music', e.target.value || null)}
          >
            <option value="">None — voice only</option>
            {assets.music.map((asset) => (
              <option key={asset.name} value={asset.name}>
                {asset.name}
              </option>
            ))}
          </Select>
          {!assets.music.length && (
            <p className="hint">
              Drop in an <code className="font-mono text-fg-2">.mp3</code> track to mix under the
              voiceover.
            </p>
          )}

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="bgmVol">
                <Waves className="h-3 w-3" />
                BGM volume
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {Number(settings.bgm_volume).toFixed(2)}
              </span>
            </div>
            <input
              id="bgmVol"
              value={settings.bgm_volume}
              onChange={(e) => onSettingsChange('bgm_volume', Number(e.target.value))}
              type="range"
              min="0"
              max="1"
              step="0.01"
              className="range"
              style={fillPct(settings.bgm_volume, 0, 1)}
            />
          </div>

          <div className="field">
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="fadeOut">
                BGM fade-out duration
              </label>
              <span className="font-mono text-[11px] text-accent-text">
                {Number(settings.bgm_fade_out_sec).toFixed(2)}s
              </span>
            </div>
            <input
              id="fadeOut"
              value={settings.bgm_fade_out_sec}
              onChange={(e) => onSettingsChange('bgm_fade_out_sec', Number(e.target.value))}
              type="range"
              min="0"
              max="10"
              step="0.25"
              className="range"
              style={fillPct(settings.bgm_fade_out_sec, 0, 10)}
            />
          </div>

          <div className="h-px bg-line-soft"></div>

          <div className="flex items-center justify-between gap-2">
            <div className="section-title">
              <Film className="h-3.5 w-3.5" />
              <span>Particle Overlay</span>
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={uploading === 'overlay'}
              onClick={() => trigger(overlayInput)}
            >
              {uploading === 'overlay' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Upload className="h-3.5 w-3.5" />
              )}
              Upload
            </button>
            <input
              ref={overlayInput}
              type="file"
              className="hidden"
              accept={acceptFor.overlay}
              onChange={(e) => onFile('overlay', e)}
            />
          </div>

          <div className="thumb-grid">
            <button
              type="button"
              className={`thumb thumb-none ${
                (settings.overlay_source || 'asset') === 'none' ||
                ((settings.overlay_source || 'asset') !== 'generated' && !selected.overlay)
                  ? 'is-selected'
                  : ''
              }`}
              title="No particle overlay"
              onClick={() => {
                onSelectedChange('overlay', null)
                onSettingsChange('overlay_source', 'none')
              }}
            >
              <Ban className="h-4 w-4" />
              <span className="absolute bottom-1 text-[9px] font-semibold">None</span>
            </button>

            <button
              type="button"
              className={`thumb thumb-none thumb-generated ${
                settings.overlay_source === 'generated' ? 'is-selected' : ''
              }`}
              title="Generated particles — control count, speed and direction below"
              onClick={() => onSettingsChange('overlay_source', 'generated')}
            >
              <Wand2 className="h-4 w-4" />
              <span className="absolute bottom-1 text-[9px] font-semibold">Auto</span>
              {settings.overlay_source === 'generated' && (
                <span className="thumb-check">
                  <Check className="h-2.5 w-2.5" strokeWidth={3.5} />
                </span>
              )}
            </button>

            {assets.overlay.map((asset) => {
              const isSelected =
                settings.overlay_source !== 'generated' &&
                settings.overlay_source !== 'none' &&
                selected.overlay === asset.name
              return (
                <button
                  key={asset.name}
                  type="button"
                  className={`thumb ${isSelected ? 'is-selected' : ''}`}
                  title={asset.name}
                  onClick={() => {
                    onSelectedChange('overlay', asset.name)
                    onSettingsChange('overlay_source', 'asset')
                  }}
                >
                  <video
                    src={asset.url + '#t=0.1'}
                    className="h-full w-full object-cover opacity-85"
                    muted
                    playsInline
                    preload="metadata"
                  ></video>
                  {isSelected && (
                    <span className="thumb-check">
                      <Check className="h-2.5 w-2.5" strokeWidth={3.5} />
                    </span>
                  )}
                  <span className="thumb-name">{asset.name}</span>
                </button>
              )
            })}
          </div>

          {settings.overlay_source === 'generated' && (
            <div className="field mt-2">
              <div className="flex items-center justify-between">
                <label className="field-label !mb-0" htmlFor="ovCount">
                  Particle count
                </label>
                <span className="font-mono text-[11px] text-accent-text">
                  {Math.round(Number(settings.overlay_count) || 110)}
                </span>
              </div>
              <input
                id="ovCount"
                type="range"
                min="10"
                max="300"
                step="5"
                className="range"
                value={settings.overlay_count ?? 110}
                onChange={(e) => onSettingsChange('overlay_count', Number(e.target.value))}
                style={fillPct(settings.overlay_count ?? 110, 10, 300)}
              />
            </div>
          )}

          {settings.overlay_source === 'generated' && (
            <div className="field">
              <div className="flex items-center justify-between">
                <label className="field-label !mb-0" htmlFor="ovSpeed">
                  Speed
                </label>
                <span className="font-mono text-[11px] text-accent-text">
                  {Number(settings.overlay_speed ?? 1).toFixed(2)}×
                </span>
              </div>
              <input
                id="ovSpeed"
                type="range"
                min="0.25"
                max="3"
                step="0.05"
                className="range"
                value={settings.overlay_speed ?? 1}
                onChange={(e) => onSettingsChange('overlay_speed', Number(e.target.value))}
                style={fillPct(settings.overlay_speed ?? 1, 0.25, 3)}
              />
            </div>
          )}

          {settings.overlay_source === 'generated' && (
            <div className="field">
              <label className="field-label" htmlFor="ovDirection">
                Direction
              </label>
              <Select
                id="ovDirection"
                value={settings.overlay_direction || 'up'}
                onChange={(e) => onSettingsChange('overlay_direction', e.target.value)}
              >
                <option value="up">Rising (up)</option>
                <option value="down">Falling (down)</option>
                <option value="left">Drifting left</option>
                <option value="right">Drifting right</option>
                <option value="diagonal_up">Diagonal up</option>
                <option value="diagonal_down">Diagonal down</option>
              </Select>
            </div>
          )}

          {settings.overlay_source === 'generated' && (
            <div className="field">
              <div className="flex items-center justify-between">
                <label className="field-label !mb-0" htmlFor="ovSize">
                  Particle size
                </label>
                <span className="font-mono text-[11px] text-accent-text">
                  {Number(settings.overlay_size ?? 1).toFixed(2)}×
                </span>
              </div>
              <input
                id="ovSize"
                type="range"
                min="0.5"
                max="2.5"
                step="0.05"
                className="range"
                value={settings.overlay_size ?? 1}
                onChange={(e) => onSettingsChange('overlay_size', Number(e.target.value))}
                style={fillPct(settings.overlay_size ?? 1, 0.5, 2.5)}
              />
            </div>
          )}

          {settings.overlay_source === 'generated' && (
            <div className="field">
              <div className="flex items-center justify-between">
                <label className="field-label !mb-0" htmlFor="ovTwinkle">
                  Twinkle
                </label>
                <span className="font-mono text-[11px] text-accent-text">
                  {Number(settings.overlay_twinkle ?? 1).toFixed(2)}
                </span>
              </div>
              <input
                id="ovTwinkle"
                type="range"
                min="0"
                max="3"
                step="0.1"
                className="range"
                value={settings.overlay_twinkle ?? 1}
                onChange={(e) => onSettingsChange('overlay_twinkle', Number(e.target.value))}
                style={fillPct(settings.overlay_twinkle ?? 1, 0, 3)}
              />
            </div>
          )}

          {settings.overlay_source !== 'none' && (
            <div className="field">
              <div className="flex items-center justify-between">
                <label className="field-label !mb-0" htmlFor="ovOpacity">
                  Overlay opacity
                </label>
                <span className="font-mono text-[11px] text-accent-text">
                  {Number(settings.overlay_opacity ?? 0.35).toFixed(2)}
                </span>
              </div>
              <input
                id="ovOpacity"
                type="range"
                min="0"
                max="1"
                step="0.01"
                className="range"
                value={settings.overlay_opacity ?? 0.35}
                onChange={(e) => onSettingsChange('overlay_opacity', Number(e.target.value))}
                style={fillPct(settings.overlay_opacity ?? 0.35, 0, 1)}
              />
            </div>
          )}
        </Group>

        {/* Watermark */}
        <Group
          id="watermark"
          title="Watermark"
          icon={Palette}
          summary={watermarkSummary}
          open={openSection === 'watermark'}
          onToggle={toggleSection}
        >
          <div className="field">
            <label className="field-label" htmlFor="wm">
              Watermark text
            </label>
            <input
              id="wm"
              value={settings.watermark_text}
              onChange={(e) => onSettingsChange('watermark_text', e.target.value)}
              className="field-input"
              placeholder="@plusemon"
            />
          </div>

          <div className="field">
            <label className="field-label" htmlFor="wmPos">
              Watermark corner
            </label>
            <Select
              id="wmPos"
              value={settings.watermark_position}
              onChange={(e) => onSettingsChange('watermark_position', e.target.value)}
            >
              {positions.map((pos) => (
                <option key={pos.value} value={pos.value}>
                  {pos.label}
                </option>
              ))}
            </Select>
          </div>
        </Group>
      </div>
    </aside>
  )
}
