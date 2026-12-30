import { useRef, useState } from 'react'
import {
  Plus,
  Trash2,
  ArrowUp,
  ArrowDown,
  ListMusic,
  Clock3,
  Languages,
  FileText,
  Sparkles,
  Mic2,
  AlertTriangle,
} from 'lucide-react'
import {
  MAX_TAGS_PER_SCRIPT,
  MAX_STYLE_CHARS,
  TAG_CATEGORIES,
  TAG_REGISTRY,
  scanSpeechTags,
  validateAudioLines,
} from '../speechTags.js'

export default function ScriptEditor({
  lines,
  warnings = [],
  activeIndex,
  dirty = false,
  ttsEngine = '',
  onLinesChange,
  onActiveIndexChange,
}) {
  const listEl = useRef(null)
  const bengaliRefs = useRef({})
  // Which optional fields are open, per line index: { [i]: { urdu, style } }.
  const [expanded, setExpanded] = useState({})
  const [tagPicker, setTagPicker] = useState(null)
  const audioIssues = validateAudioLines(lines)
  const tagsUsed = lines.reduce(
    (count, line) => count + scanSpeechTags(line.bengali).length,
    0,
  )

  function select(i) {
    onActiveIndexChange(Math.min(Math.max(0, i), Math.max(0, lines.length - 1)))
  }

  function addLine() {
    const last = lines[lines.length - 1]
    const start = last && Number.isFinite(Number(last.end)) ? Number(last.end) : 0
    const next = [
      ...lines,
      {
        bengali: '',
        urdu: '',
        style: '',
        start: Math.round(start * 10) / 10,
        end: Math.round((start + 2.5) * 10) / 10,
      },
    ]
    onLinesChange(next)
    onActiveIndexChange(next.length - 1)
    requestAnimationFrame(() => {
      const cards = listEl.current?.querySelectorAll('[data-line-card]')
      cards?.[cards.length - 1]?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    })
  }

  function removeLine(i) {
    const next = lines.filter((_, idx) => idx !== i)
    onLinesChange(next)
    setExpanded({})
    if (activeIndex >= next.length) {
      onActiveIndexChange(Math.max(0, next.length - 1))
    } else if (i < activeIndex) {
      onActiveIndexChange(activeIndex - 1)
    }
  }

  function moveLine(i, delta) {
    const j = i + delta
    if (j < 0 || j >= lines.length) return
    const arr = [...lines]
    ;[arr[i], arr[j]] = [arr[j], arr[i]]
    onLinesChange(arr)
    setExpanded({})
    if (activeIndex === i) onActiveIndexChange(j)
    else if (activeIndex === j) onActiveIndexChange(i)
  }

  function updateLine(i, patch) {
    onLinesChange(lines.map((line, idx) => (idx === i ? { ...line, ...patch } : line)))
  }

  function insertTag(i, tagId) {
    const line = lines[i]
    if (!line) return
    const el = bengaliRefs.current[i]
    const text = String(line.bengali || '')
    const start = el && Number.isFinite(el.selectionStart) ? el.selectionStart : text.length
    const end = el && Number.isFinite(el.selectionEnd) ? el.selectionEnd : start
    const before = text.slice(0, start)
    const after = text.slice(end)
    const prefix = before && !/\s$/.test(before) ? ' ' : ''
    const suffix = after && !/^\s/.test(after) ? ' ' : ''
    const insertion = `${prefix}<${tagId}>${suffix}`
    updateLine(i, { bengali: before + insertion + after })
    setTagPicker(null)
    requestAnimationFrame(() => {
      const next = bengaliRefs.current[i]
      if (!next) return
      const cursor = (before + insertion).length
      next.focus()
      next.setSelectionRange(cursor, cursor)
    })
  }

  function onNumericBlur(line, i, key) {
    const v = Number(line[key])
    updateLine(i, { [key]: Number.isFinite(v) && v >= 0 ? Math.round(v * 100) / 100 : 0 })
  }

  function toggleField(i, key) {
    setExpanded((prev) => ({
      ...prev,
      [i]: { ...(prev[i] || {}), [key]: !prev[i]?.[key] },
    }))
  }

  return (
    <aside className="script-pane panel">
      {/* Header */}
      <div className="panel-head">
        <span className="head-title">
          <ListMusic className="h-3.5 w-3.5 shrink-0" />
          Script &amp; Timeline
        </span>
        <div className="head-right">
          <span className="panel-count">
            {lines.length} {lines.length === 1 ? 'line' : 'lines'}
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            title="Add a new script line"
            onClick={addLine}
          >
            <Plus className="h-3.5 w-3.5" />
            Add line
          </button>
        </div>
      </div>

      {/* Validation warnings from script generation */}
      {warnings.length > 0 && (
        <div className="mx-3 mb-2 shrink-0">
          <div className="notice" role="status">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <div className="min-w-0 space-y-0.5">
              <div className="font-semibold">Script warnings</div>
              <ul className="list-disc space-y-0.5 pl-4">
                {warnings.map((warning, idx) => (
                  <li key={idx}>{warning}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* Scrollable list */}
      <div ref={listEl} className="panel-scroll script-list min-h-0 flex-1">
        {!lines.length && (
          <div className="empty-card">
            <div className="empty-icon">
              <FileText className="h-5 w-5" />
            </div>
            <div className="space-y-1">
              <h3 className="text-[13px] font-bold text-fg">No script yet</h3>
              <p className="max-w-[250px] text-[11.5px] leading-relaxed text-fg-3">
                Enter a topic on the left and use{' '}
                <span className="inline-flex items-center gap-1 font-semibold text-accent-text">
                  <Sparkles className="h-3 w-3" /> Generate Script
                </span>{' '}
                in the top bar, or build the lines by hand.
              </p>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={addLine}>
              <Plus className="h-3.5 w-3.5" />
              Add first line
            </button>
          </div>
        )}

        {lines.map((line, i) => {
          const open = expanded[i] || {}
          const hasUrdu = !!(line.urdu || '').trim()
          const hasStyle = !!(line.style || '').trim()
          const lineIssues = audioIssues.filter((issue) => issue.index === i)
          return (
            <article
              key={i}
              data-line-card=""
              className={`line-card ${activeIndex === i ? 'active' : ''}`}
              onFocus={() => select(i)}
              onClick={() => select(i)}
            >
              {/* Card top bar */}
              <div className="card-top">
                <button
                  type="button"
                  className="line-index"
                  title={'Preview line ' + (i + 1)}
                  onClick={(e) => {
                    e.stopPropagation()
                    select(i)
                  }}
                >
                  {String(i + 1).padStart(2, '0')}
                </button>

                <div className="times">
                  <Clock3 className="h-3 w-3 shrink-0" />
                  <input
                    value={line.start}
                    onChange={(e) =>
                      updateLine(i, {
                        start: e.target.value === '' ? '' : Number(e.target.value),
                      })
                    }
                    type="number"
                    step="0.1"
                    min="0"
                    className="time-input"
                    title="Start time (seconds)"
                    aria-label="Start time in seconds"
                    onBlur={() => onNumericBlur(line, i, 'start')}
                    onClick={(e) => e.stopPropagation()}
                  />
                  <span className="time-arrow">→</span>
                  <input
                    value={line.end}
                    onChange={(e) =>
                      updateLine(i, {
                        end: e.target.value === '' ? '' : Number(e.target.value),
                      })
                    }
                    type="number"
                    step="0.1"
                    min="0"
                    className="time-input"
                    title="End time (seconds)"
                    aria-label="End time in seconds"
                    onBlur={() => onNumericBlur(line, i, 'end')}
                    onClick={(e) => e.stopPropagation()}
                  />
                </div>

                <div className="card-tools">
                  <button
                    type="button"
                    className="icon-btn"
                    disabled={i === 0}
                    title="Move line up"
                    onClick={(e) => {
                      e.stopPropagation()
                      moveLine(i, -1)
                    }}
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    className="icon-btn"
                    disabled={i === lines.length - 1}
                    title="Move line down"
                    onClick={(e) => {
                      e.stopPropagation()
                      moveLine(i, 1)
                    }}
                  >
                    <ArrowDown className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    className="icon-btn icon-btn-danger"
                    title="Remove line"
                    onClick={(e) => {
                      e.stopPropagation()
                      removeLine(i)
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              {/* Always-visible Bengali line + optional Urdu / delivery style */}
              <div className="card-body">
                <div className="field-head">
                  <span className="field-caption">Bengali</span>
                  <span className="char-count">{(line.bengali || '').length} chars</span>
                </div>
                <textarea
                  ref={(el) => {
                    bengaliRefs.current[i] = el
                  }}
                  value={line.bengali}
                  onChange={(e) => updateLine(i, { bengali: e.target.value })}
                  rows="1"
                  lang="bn"
                  dir="ltr"
                  spellCheck="false"
                  className="line-textarea font-bengali"
                  placeholder="বাংলা কবিতার লাইন লিখুন…"
                  onClick={(e) => e.stopPropagation()}
                />
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10.5px] leading-snug text-fg-3">
                  <span>
                    Vocal tags &lt;tag&gt; (or [tag]) · {tagsUsed}/{MAX_TAGS_PER_SCRIPT} used
                  </span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm !px-1.5 !py-0.5 !text-[10px]"
                    title="Insert a vocal tag at the cursor"
                    aria-expanded={tagPicker === i}
                    onClick={(e) => {
                      e.stopPropagation()
                      select(i)
                      setTagPicker(tagPicker === i ? null : i)
                    }}
                  >
                    + Tag
                  </button>
                </div>
                {tagPicker === i && (
                  <div
                    className="mt-1.5 max-h-56 space-y-1.5 overflow-y-auto rounded-md border border-line bg-panel p-2"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {TAG_CATEGORIES.map((category) => {
                      const tags = TAG_REGISTRY.filter((tag) => tag.category === category.id)
                      if (!tags.length) return null
                      return (
                        <div key={category.id}>
                          <div className="mb-0.5 text-[10px] font-semibold text-fg-2">
                            {category.label}
                          </div>
                          <div className="flex flex-wrap gap-1">
                            {tags.map((tag) => (
                              <button
                                key={tag.id}
                                type="button"
                                className="rounded border border-line px-1.5 py-0.5 text-[10px] text-fg-2 hover:border-accent hover:text-accent-text"
                                title={tag.when}
                                onClick={() => insertTag(i, tag.id)}
                              >
                                &lt;{tag.id}&gt;
                              </button>
                            ))}
                          </div>
                        </div>
                      )
                    })}
                    <p className="pt-1 text-[10px] leading-snug text-fg-3">
                      Gemini uses all tags; Edge/ElevenLabs strip vocal tags and render
                      short/long pauses as silence.
                      {ttsEngine && ttsEngine !== 'gemini-tts'
                        ? ' Current engine: no vocal-tag support.'
                        : ''}
                    </p>
                  </div>
                )}
                {lineIssues.map((issue, idx) => (
                  <p
                    key={idx}
                    className="mt-1 text-[10.5px] leading-snug text-danger-text"
                    role="alert"
                  >
                    {issue.message}
                  </p>
                ))}

                <div className="disclosure-row">
                  <button
                    type="button"
                    className="disclosure"
                    aria-expanded={!!open.urdu}
                    aria-controls={`urdu-${i}`}
                    title="Edit Urdu translation"
                    onClick={(e) => {
                      e.stopPropagation()
                      toggleField(i, 'urdu')
                    }}
                  >
                    <Languages className="h-3.5 w-3.5 shrink-0" />
                    <span>Urdu translation</span>
                    {hasUrdu && !open.urdu && (
                      <i className="has-value" aria-hidden="true"></i>
                    )}
                    <svg
                      viewBox="0 0 24 24"
                      className="h-3 w-3 shrink-0"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="m6 9 6 6 6-6" />
                    </svg>
                  </button>
                  <button
                    type="button"
                    className="disclosure"
                    aria-expanded={!!open.style}
                    aria-controls={`style-${i}`}
                    title="Edit delivery style for Gemini TTS"
                    onClick={(e) => {
                      e.stopPropagation()
                      toggleField(i, 'style')
                    }}
                  >
                    <Mic2 className="h-3.5 w-3.5 shrink-0" />
                    <span>Delivery style</span>
                    {hasStyle && !open.style && (
                      <i className="has-value" aria-hidden="true"></i>
                    )}
                    <svg
                      viewBox="0 0 24 24"
                      className="h-3 w-3 shrink-0"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="m6 9 6 6 6-6" />
                    </svg>
                  </button>
                </div>

                {open.urdu && (
                  <div className="extra-field">
                    <div className="field-head">
                      <label className="field-caption" htmlFor={`urdu-${i}`}>
                        Urdu translation
                      </label>
                      <span className="char-count">{(line.urdu || '').length} chars</span>
                    </div>
                    <textarea
                      id={`urdu-${i}`}
                      value={line.urdu}
                      onChange={(e) => updateLine(i, { urdu: e.target.value })}
                      rows="1"
                      lang="ur"
                      dir="rtl"
                      spellCheck="false"
                      className="line-textarea font-urdu urdu-input"
                      placeholder="اردو ترجمہ لکھیں…"
                      onClick={(e) => e.stopPropagation()}
                    />
                  </div>
                )}

                {open.style && (
                  <div className="extra-field">
                    <div className="field-head">
                      <label className="field-caption" htmlFor={`style-${i}`}>
                        Delivery style (Gemini TTS)
                      </label>
                      <span className="char-count">
                        {(line.style || '').length}/{MAX_STYLE_CHARS}
                      </span>
                    </div>
                    <input
                      id={`style-${i}`}
                      value={line.style || ''}
                      onChange={(e) => updateLine(i, { style: e.target.value })}
                      type="text"
                      dir="ltr"
                      className="field-input !h-8 !text-[11.5px]"
                      placeholder="e.g. warm, slow storytelling — empty for plain TTS"
                      onClick={(e) => e.stopPropagation()}
                    />
                    <p className="mt-1 text-[10.5px] leading-snug text-fg-3">
                      Short English direction that fits this line's emotion and the overall
                      mood.
                    </p>
                  </div>
                )}
              </div>
            </article>
          )
        })}

        {lines.length > 0 && (
          <button type="button" className="add-dashed" onClick={addLine}>
            <Plus className="h-3.5 w-3.5" />
            Add another line
          </button>
        )}
      </div>

      {/* Footer hint */}
      <div className={`script-foot ${dirty ? 'is-dirty' : ''}`}>
        {dirty ? (
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        ) : (
          <Clock3 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        )}
        <p>
          {dirty ? (
            <>
              Script changed — the voiceover and render are out of date. Regenerate the voice,
              then render again to bake in the new lines.
            </>
          ) : (
            <>
              Edit text, order and timestamps freely. Changes are baked in when you run{' '}
              <strong>Generate Voice</strong> or <strong>Render</strong>.
            </>
          )}
        </p>
      </div>
    </aside>
  )
}
