import { useRef } from 'react'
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
} from 'lucide-react'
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
]

const engineLabels = {
  'edge-tts': 'Edge TTS',
  elevenlabs: 'ElevenLabs',
  'gemini-tts': 'Gemini TTS',
}

const acceptFor = {
  background: 'image/png,image/jpeg,image/webp',
  music: '.mp3,audio/mpeg',
  overlay: '.mp4,.webm,.mov,video/mp4,video/webm,video/quicktime',
}

function fillPct(value, min, max) {
  const pct = ((Number(value) - min) / (max - min)) * 100
  const clamped = Math.min(100, Math.max(0, pct))
  return {
    background: `linear-gradient(to right, #e8b06a 0%, #e8b06a ${clamped}%, #232833 ${clamped}%, #232833 100%)`,
  }
}

function Group({ id, title, icon: Icon, summary, open, onToggle, children }) {
  return (
    <section className="overflow-hidden rounded-xl border border-line bg-panel-2/40">
      <button
        type="button"
        className="flex w-full items-center gap-2 px-3 py-2.5 text-left transition hover:bg-panel-2"
        onClick={() => onToggle(id)}
        aria-expanded={open}
      >
        <Icon className={`h-3.5 w-3.5 shrink-0 ${open ? 'text-gold' : 'text-slate-500'}`} />
        <span
          className={`shrink-0 text-[10px] font-bold uppercase tracking-[0.14em] ${
            open ? 'text-slate-300' : 'text-slate-400'
          }`}
        >
          {title}
        </span>
        {!open && summary && (
          <span className="ml-auto min-w-0 truncate text-[10.5px] text-slate-500">
            {summary}
          </span>
        )}
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 text-slate-500 transition-transform ${
            open || !summary ? 'ml-auto' : 'ml-1'
          } ${open ? '' : '-rotate-90'}`}
        />
      </button>
      {open && (
        <div className="space-y-3.5 border-t border-line-soft px-3 py-3.5">{children}</div>
      )}
    </section>
  )
}

export default function SidebarControls({
  settings,
  selected,
  topic,
  assets,
  fonts = { bengali: [], urdu: [] },
  captionTab = 'bengali',
  busy = null,
  uploading = null,
  health = null,
  openSection = 'concept',
  onOpenSectionChange,
  onTopicChange,
  onSettingsChange,
  onSelectedChange,
  onCaptionTabChange,
  onCaptionChange,
  onGenerateScript,
  onUpload,
}) {
  const bgInput = useRef(null)
  const musicInput = useRef(null)
  const overlayInput = useRef(null)

  const hasLlmKey = health?.has_gemini_key || health?.has_openai_key
  const activeLang = captionTab === 'urdu' ? 'urdu' : 'bengali'
  const activeCaption = captionConfig(settings, activeLang)
  const activeGeo = captionGeometry(activeCaption)
  const activeFonts = fonts?.[activeLang]?.length
    ? fonts[activeLang]
    : [{ name: activeCaption.font, label: activeCaption.font }]

  const conceptSummary = topic.trim() ? topic.trim() : 'No topic yet'
  const voiceSummary = `${engineLabels[settings.tts_engine] || settings.tts_engine}${
    settings.voice ? ` · ${settings.voice}` : ''
  }`
  const captionsSummary = `Bangla${
    settings.urdu_show !== false ? ' + Urdu' : ''
  } · ${settings.bengali_font}`
  const backgroundSummary = `${
    selected.background ? 'Image' : 'Gradient'
  }${selected.music ? ' + music' : ''}`
  const watermarkSummary = settings.watermark_text?.trim()
    ? settings.watermark_text
    : 'No watermark'

  function toggleSection(id) {
    onOpenSectionChange?.(openSection === id ? null : id)
  }

  function setCaption(key, value) {
    onCaptionChange?.(activeLang, { [key]: value })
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

  function onFile(kind, event) {
    const file = event.target.files?.[0]
    if (file) onUpload({ kind, file })
    event.target.value = ''
  }

  function changeEngine(value) {
    onSettingsChange('tts_engine', value)
    const geminiNames = geminiVoices.map(([name]) => name)
    const current = settings.voice || ''
    if (value === 'gemini-tts' && current && !geminiNames.includes(current)) {
      onSettingsChange('voice', '')
    } else if (value !== 'gemini-tts' && geminiNames.includes(current)) {
      onSettingsChange('voice', '')
    }
  }

  return (
    <aside className="sidebar-controls flex h-full min-h-0 flex-col border-r border-line bg-panel">
      <div className="flex shrink-0 items-center gap-2 border-b border-line px-4 py-3">
        <Wand2 className="h-3.5 w-3.5 text-gold" />
        <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-slate-400">
          Controls
        </span>
        <span className="ml-auto text-[10px] text-slate-500">Open one group at a time</span>
      </div>

      <div className="panel-scroll flex-1 space-y-2.5 px-3 py-3">
        {/* Concept */}
        <Group
          id="concept"
          title="Concept"
          icon={Wand2}
          summary={conceptSummary}
          open={openSection === 'concept'}
          onToggle={toggleSection}
        >
          <div>
            <label className="field-label" htmlFor="topic">
              Topic or mood
            </label>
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
              className="field-input resize-none leading-relaxed"
              placeholder="e.g. একাকীত্ব ও রাতের নীরবতা"
            ></textarea>
            <p className="mt-1.5 text-[10.5px] leading-relaxed text-slate-500">
              Use the gold <span className="font-semibold text-slate-400">Generate Script</span>{' '}
              button at the top to write the poem.
            </p>
          </div>

          <div>
            <label className="field-label" htmlFor="provider">
              LLM provider
            </label>
            <select
              id="provider"
              value={settings.provider}
              onChange={(e) => onSettingsChange('provider', e.target.value)}
              className="field-select"
            >
              <option value="auto">Auto (Gemini first, then OpenAI)</option>
              <option value="gemini">Gemini</option>
              <option value="openai">OpenAI / compatible</option>
            </select>
          </div>

          {health && !hasLlmKey && (
            <p className="flex items-start gap-2 rounded-lg border border-amber-400/15 bg-amber-400/5 px-2.5 py-2 text-[11px] leading-relaxed text-amber-200/80">
              <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0 text-amber-400/80" />
              <span>
                No LLM key found in <code className="text-amber-200">.env</code>. Add{' '}
                <code className="text-amber-200">GEMINI_API_KEY</code> or{' '}
                <code className="text-amber-200">OPENAI_API_KEY</code>, or write lines manually
                on the right.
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
          <div>
            <label className="field-label" htmlFor="tts">
              TTS provider
            </label>
            <select
              id="tts"
              value={settings.tts_engine}
              onChange={(e) => changeEngine(e.target.value)}
              className="field-select"
            >
              <option value="edge-tts">Edge TTS — free, Bengali neural voice</option>
              <option value="elevenlabs">ElevenLabs — needs API key</option>
              <option value="gemini-tts">Gemini TTS — emotional, style per line</option>
            </select>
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
                      className={`rounded-lg border px-2.5 py-2 text-left transition ${
                        isActive
                          ? 'border-gold bg-gold/10 text-slate-100'
                          : 'border-line bg-panel-2 text-slate-400 hover:border-slate-500'
                      }`}
                      title={model.value}
                    >
                      <span className="block text-[11.5px] font-bold">{model.label}</span>
                      <span className="block text-[10px] text-slate-500">{model.hint}</span>
                      <span
                        className={`mt-1 block font-mono text-[10px] ${
                          used >= limit
                            ? 'text-red-400'
                            : used >= limit - 2
                              ? 'text-amber-300'
                              : 'text-slate-500'
                        }`}
                      >
                        today {used}/{limit}
                      </span>
                    </button>
                  )
                })}
              </div>
              {health?.quota?.reset_at && (
                <p className="text-[10.5px] leading-relaxed text-slate-500">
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

          <div>
            <label className="field-label" htmlFor="voice">
              Voice
            </label>
            {settings.tts_engine === 'gemini-tts' ? (
              <select
                id="voice"
                value={settings.voice}
                onChange={(e) => onSettingsChange('voice', e.target.value)}
                className="field-select"
              >
                <option value="">Default — {health?.gemini_tts_voice || 'Sulafat'}</option>
                {geminiVoices.map(([name, mood]) => (
                  <option key={name} value={name}>
                    {name} — {mood}
                  </option>
                ))}
              </select>
            ) : (
              <input
                id="voice"
                value={settings.voice}
                onChange={(e) => onSettingsChange('voice', e.target.value)}
                className="field-input"
                placeholder={
                  settings.tts_engine === 'elevenlabs'
                    ? 'ElevenLabs voice ID (default from .env)'
                    : 'bn-BD-NabanitaNeural'
                }
              />
            )}
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="voiceVol">
                <Volume2 className="inline w-3 h-3 -mt-0.5 mr-1 text-slate-500" />
                Voice volume
              </label>
              <span className="font-mono text-[11px] text-gold">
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
              className="range mt-2.5"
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
          <div className="grid grid-cols-2 gap-1 rounded-lg border border-line bg-panel-2 p-1">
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
                  className={`flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-[11.5px] font-bold transition ${
                    isActive
                      ? 'bg-gold/15 text-gold'
                      : 'text-slate-400 hover:bg-panel-3 hover:text-slate-200'
                  }`}
                >
                  {label}
                  {!shown && <span className="text-[9px] font-medium text-slate-500">hidden</span>}
                </button>
              )
            })}
          </div>

          <label className="flex items-center justify-between rounded-lg border border-line bg-panel-2 px-3 py-2">
            <span className="text-[11.5px] font-semibold text-slate-300">
              Show {activeLang === 'urdu' ? 'Urdu' : 'Bangla'} caption
            </span>
            <input
              type="checkbox"
              checked={activeCaption.show}
              onChange={(e) => setCaption('show', e.target.checked)}
              className="h-4 w-4 accent-[#e8b06a]"
            />
          </label>

          <div>
            <label className="field-label" htmlFor="capFont">
              <Type className="inline w-3 h-3 -mt-0.5 mr-1 text-slate-500" />
              Font (bundled for libass)
            </label>
            <select
              id="capFont"
              value={activeCaption.font}
              onChange={(e) => setCaption('font', e.target.value)}
              className="field-select"
            >
              {activeFonts.map((font) => (
                <option key={font.name} value={font.name}>
                  {font.label || font.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capSize">
                Size
              </label>
              <span className="font-mono text-[11px] text-gold">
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
              className="range mt-2.5"
              style={fillPct(activeCaption.size, 12, 160)}
            />
          </div>

          <div>
            <label className="field-label">Style presets</label>
            <div className="grid grid-cols-2 gap-1.5">
              {CAPTION_PRESETS.map((preset) => (
                <button
                  key={preset.name}
                  type="button"
                  onClick={() => onCaptionChange?.(activeLang, preset.patch)}
                  className="rounded-lg border border-line bg-panel-2 px-2 py-1.5 text-[11px] font-semibold text-slate-300 transition hover:border-gold/40 hover:text-gold"
                >
                  {preset.name}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="field-label" htmlFor="capColor">
                Text color
              </label>
              <div className="flex items-center gap-2 rounded-lg border border-line bg-[#0a0c11] px-2 py-1.5">
                <input
                  id="capColor"
                  type="color"
                  value={activeCaption.color}
                  onChange={(e) => setCaption('color', e.target.value.toUpperCase())}
                  className="h-6 w-8 cursor-pointer rounded border border-line bg-transparent p-0"
                />
                <span className="font-mono text-[10px] text-slate-400">
                  {activeCaption.color}
                </span>
              </div>
            </div>
            <div>
              <label className="field-label" htmlFor="capOutlineColor">
                Outline color
              </label>
              <div className="flex items-center gap-2 rounded-lg border border-line bg-[#0a0c11] px-2 py-1.5">
                <input
                  id="capOutlineColor"
                  type="color"
                  value={activeCaption.outline_color}
                  onChange={(e) => setCaption('outline_color', e.target.value.toUpperCase())}
                  className="h-6 w-8 cursor-pointer rounded border border-line bg-transparent p-0"
                />
                <span className="font-mono text-[10px] text-slate-400">
                  {activeCaption.outline_color}
                </span>
              </div>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capOutline">
                Outline width
              </label>
              <span className="font-mono text-[11px] text-gold">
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
              className="range mt-2.5"
              style={fillPct(activeCaption.outline_width, 0, 12)}
            />
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capShadow">
                Shadow
              </label>
              <span className="font-mono text-[11px] text-gold">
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
              className="range mt-2.5"
              style={fillPct(activeCaption.shadow, 0, 12)}
            />
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capOpacity">
                Opacity
              </label>
              <span className="font-mono text-[11px] text-gold">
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
              className="range mt-2.5"
              style={fillPct(activeCaption.opacity, 0, 1)}
            />
          </div>

          <div className="space-y-2 rounded-lg border border-line bg-panel-2 p-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="field-label !mb-0">
                Position <span className="text-[10px] text-slate-500">(1080×1920)</span>
              </span>
              <div className="flex gap-1">
                <button
                  type="button"
                  className="btn btn-ghost !px-2 !py-1 !text-[10.5px]"
                  onClick={centerCaption}
                >
                  Center
                </button>
                <button
                  type="button"
                  className="btn btn-ghost !px-2 !py-1 !text-[10.5px]"
                  onClick={resetCaption}
                >
                  Reset
                </button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="flex items-center gap-1.5 text-[10.5px] text-slate-500">
                X
                <input
                  type="number"
                  min={MIN_X}
                  max={MAX_X}
                  step="1"
                  value={Math.round(activeGeo.x)}
                  onChange={(e) => setCaptionPosition(e.target.value, activeGeo.y)}
                  className="field-input !px-2 !py-1.5 !text-[11px]"
                />
              </label>
              <label className="flex items-center gap-1.5 text-[10.5px] text-slate-500">
                Y
                <input
                  type="number"
                  min="0"
                  max={CANVAS_H}
                  step="1"
                  value={Math.round(activeGeo.y)}
                  onChange={(e) => setCaptionPosition(activeGeo.x, e.target.value)}
                  className="field-input !px-2 !py-1.5 !text-[11px]"
                />
              </label>
            </div>
            <p className="text-[10px] leading-relaxed text-slate-500">
              Drag the caption directly on the preview, or type canvas coordinates above.
            </p>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="capFade">
                Fade duration
              </label>
              <span className="font-mono text-[11px] text-gold">
                {activeCaption.fade_ms} ms
              </span>
            </div>
            <input
              id="capFade"
              value={activeCaption.fade_ms}
              onChange={(e) => setCaption('fade_ms', Number(e.target.value))}
              type="range"
              min="0"
              max="1500"
              step="50"
              className="range mt-2.5"
              style={fillPct(activeCaption.fade_ms, 0, 1500)}
            />
          </div>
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
          <div className="flex items-center justify-between">
            <div className="section-title">
              <ImageIcon className="w-3.5 h-3.5 text-gold" />
              <span>Background</span>
            </div>
            <button
              className="btn btn-ghost !px-2 !py-1 !text-[11px]"
              disabled={uploading === 'background'}
              onClick={() => trigger(bgInput)}
            >
              {uploading === 'background' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Upload className="w-3.5 h-3.5" />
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

          <div className="grid grid-cols-3 gap-2">
            <button
              className={`group relative flex aspect-[9/14] items-center justify-center rounded-lg border border-dashed border-line bg-panel-2 text-slate-500 transition hover:border-slate-500 hover:text-slate-300 ${
                !selected.background
                  ? '!border-gold/70 !text-gold ring-2 ring-gold/25'
                  : ''
              }`}
              title="No background image (moody gradient)"
              onClick={() => onSelectedChange('background', null)}
            >
              <Ban className="w-4 h-4" />
              <span className="absolute bottom-1 text-[9px] font-semibold">None</span>
            </button>

            {assets.background.map((asset) => (
              <button
                key={asset.name}
                className={`group relative aspect-[9/14] overflow-hidden rounded-lg border border-line bg-panel-2 transition hover:border-slate-500 ${
                  selected.background === asset.name
                    ? 'border-gold ring-2 ring-gold/40'
                    : ''
                }`}
                title={asset.name}
                onClick={() => onSelectedChange('background', asset.name)}
              >
                <img
                  src={asset.url}
                  alt={asset.name}
                  className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                  loading="lazy"
                />
                {selected.background === asset.name && (
                  <span className="absolute right-1 top-1 flex h-4 w-4 items-center justify-center rounded-full bg-gold text-ink">
                    <Check className="w-2.5 h-2.5" strokeWidth={3.5} />
                  </span>
                )}
              </button>
            ))}
          </div>

          {!assets.background.length && (
            <p className="text-[11px] leading-relaxed text-slate-500">
              No background images yet. Upload a JPG, PNG or WebP (9:16 works best).
            </p>
          )}

          <div className="h-px bg-line-soft"></div>

          <div className="flex items-center justify-between">
            <div className="section-title">
              <Music2 className="w-3.5 h-3.5 text-gold" />
              <span>Background Music</span>
            </div>
            <button
              className="btn btn-ghost !px-2 !py-1 !text-[11px]"
              disabled={uploading === 'music'}
              onClick={() => trigger(musicInput)}
            >
              {uploading === 'music' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Upload className="w-3.5 h-3.5" />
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

          <select
            value={selected.music ?? ''}
            onChange={(e) => onSelectedChange('music', e.target.value || null)}
            className="field-select"
          >
            <option value="">None — voice only</option>
            {assets.music.map((asset) => (
              <option key={asset.name} value={asset.name}>
                {asset.name}
              </option>
            ))}
          </select>
          {!assets.music.length && (
            <p className="text-[11px] text-slate-500">
              Drop in an <code className="text-slate-400">.mp3</code> track to mix under the
              voiceover.
            </p>
          )}

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="bgmVol">
                <Waves className="inline w-3 h-3 -mt-0.5 mr-1 text-slate-500" />
                BGM volume
              </label>
              <span className="font-mono text-[11px] text-gold">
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
              className="range mt-2.5"
              style={fillPct(settings.bgm_volume, 0, 1)}
            />
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label className="field-label !mb-0" htmlFor="fadeOut">
                BGM fade-out duration
              </label>
              <span className="font-mono text-[11px] text-gold">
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
              className="range mt-2.5"
              style={fillPct(settings.bgm_fade_out_sec, 0, 10)}
            />
          </div>

          <div className="h-px bg-line-soft"></div>

          <div className="flex items-center justify-between">
            <div className="section-title">
              <Film className="w-3.5 h-3.5 text-gold" />
              <span>Particle Overlay</span>
            </div>
            <button
              className="btn btn-ghost !px-2 !py-1 !text-[11px]"
              disabled={uploading === 'overlay'}
              onClick={() => trigger(overlayInput)}
            >
              {uploading === 'overlay' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Upload className="w-3.5 h-3.5" />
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

          <div className="grid grid-cols-3 gap-2">
            <button
              className={`relative flex aspect-[9/14] items-center justify-center rounded-lg border border-dashed border-line bg-panel-2 text-slate-500 transition hover:border-slate-500 hover:text-slate-300 ${
                !selected.overlay ? '!border-gold/70 !text-gold ring-2 ring-gold/25' : ''
              }`}
              title="No particle overlay"
              onClick={() => onSelectedChange('overlay', null)}
            >
              <Ban className="w-4 h-4" />
              <span className="absolute bottom-1 text-[9px] font-semibold">None</span>
            </button>

            {assets.overlay.map((asset) => (
              <button
                key={asset.name}
                className={`group relative aspect-[9/14] overflow-hidden rounded-lg border border-line bg-panel-2 transition hover:border-slate-500 ${
                  selected.overlay === asset.name ? 'border-gold ring-2 ring-gold/40' : ''
                }`}
                title={asset.name}
                onClick={() => onSelectedChange('overlay', asset.name)}
              >
                <video
                  src={asset.url + '#t=0.1'}
                  className="h-full w-full object-cover opacity-85"
                  muted
                  playsInline
                  preload="metadata"
                ></video>
                {selected.overlay === asset.name && (
                  <span className="absolute right-1 top-1 flex h-4 w-4 items-center justify-center rounded-full bg-gold text-ink">
                    <Check className="w-2.5 h-2.5" strokeWidth={3.5} />
                  </span>
                )}
                <span className="pointer-events-none absolute inset-x-0 bottom-0 truncate bg-gradient-to-t from-black/80 to-transparent px-1 pb-1 pt-3 text-left text-[9px] text-slate-200">
                  {asset.name}
                </span>
              </button>
            ))}
          </div>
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
          <div>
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

          <div>
            <label className="field-label" htmlFor="wmPos">
              Watermark corner
            </label>
            <select
              id="wmPos"
              value={settings.watermark_position}
              onChange={(e) => onSettingsChange('watermark_position', e.target.value)}
              className="field-select"
            >
              {positions.map((pos) => (
                <option key={pos.value} value={pos.value}>
                  {pos.label}
                </option>
              ))}
            </select>
          </div>
        </Group>
      </div>
    </aside>
  )
}
