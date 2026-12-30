import { useRef } from 'react'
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

export default function ScriptEditor({
  lines,
  activeIndex,
  dirty = false,
  onLinesChange,
  onActiveIndexChange,
}) {
  const listEl = useRef(null)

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
    if (activeIndex === i) onActiveIndexChange(j)
    else if (activeIndex === j) onActiveIndexChange(i)
  }

  function updateLine(i, patch) {
    onLinesChange(lines.map((line, idx) => (idx === i ? { ...line, ...patch } : line)))
  }

  function onNumericBlur(line, i, key) {
    const v = Number(line[key])
    updateLine(i, { [key]: Number.isFinite(v) && v >= 0 ? Math.round(v * 100) / 100 : 0 })
  }

  return (
    <aside className="flex h-full min-h-0 flex-col border-l border-line bg-panel">
      {/* Header */}
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-line px-4">
        <div className="flex items-center gap-2">
          <ListMusic className="w-3.5 h-3.5 text-gold" />
          <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-slate-400">
            Script & Timeline
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="font-mono text-[10.5px] text-slate-500">
            {lines.length} {lines.length === 1 ? 'line' : 'lines'}
          </span>
          <button
            className="btn btn-secondary !px-2.5 !py-1 !text-[11px]"
            title="Add a new script line"
            onClick={addLine}
          >
            <Plus className="w-3.5 h-3.5" />
            Add line
          </button>
        </div>
      </div>

      {/* Scrollable list */}
      <div ref={listEl} className="panel-scroll min-h-0 flex-1 space-y-2.5 px-3 py-3">
        {/* Empty state */}
        {!lines.length && (
          <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-line bg-panel-2/60 px-5 py-10 text-center">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-line bg-panel-2">
              <FileText className="w-5 h-5 text-slate-500" />
            </div>
            <div className="space-y-1.5">
              <h3 className="text-[13px] font-bold text-slate-200">No script yet</h3>
              <p className="text-[11.5px] leading-relaxed text-slate-500">
                Enter a topic on the left and hit{' '}
                <span className="inline-flex items-center gap-1 font-semibold text-gold">
                  <Sparkles className="w-3 h-3" /> Generate Script</span
                >, or build the lines by hand.
              </p>
            </div>
            <button className="btn btn-secondary !mt-1" onClick={addLine}>
              <Plus className="w-4 h-4" />
              Add first line
            </button>
          </div>
        )}

        {/* Line cards */}
        {lines.map((line, i) => (
          <article
            key={i}
            data-line-card=""
            className={`group rounded-xl border bg-panel-2/80 transition ${
              activeIndex === i
                ? 'border-gold/55 shadow-[0_0_0_1px_rgba(232,176,106,0.15),0_10px_30px_-16px_rgba(232,176,106,0.35)] bg-[#14161f]'
                : 'border-line hover:border-[#2b3140]'
            }`}
            onFocus={() => select(i)}
            onClick={() => select(i)}
          >
            {/* Card top bar */}
            <div className="flex items-center gap-2 border-b border-line-soft px-3 py-2">
              <button
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[11px] font-bold transition ${
                  activeIndex === i
                    ? 'bg-gold text-ink'
                    : 'bg-panel-3 text-slate-400 hover:text-slate-200'
                }`}
                title={'Preview line ' + (i + 1)}
                onClick={(e) => {
                  e.stopPropagation()
                  select(i)
                }}
              >
                {String(i + 1).padStart(2, '0')}
              </button>

              <div className="flex flex-1 items-center justify-end gap-1.5">
                <Clock3 className="mr-0.5 h-3 w-3 shrink-0 text-slate-600" />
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
                <span className="text-[10px] text-slate-600">→</span>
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

              <div className="flex items-center gap-0.5 border-l border-line-soft pl-1.5">
                <button
                  className="icon-btn !h-6 !w-6"
                  disabled={i === 0}
                  title="Move line up"
                  onClick={(e) => {
                    e.stopPropagation()
                    moveLine(i, -1)
                  }}
                >
                  <ArrowUp className="w-3 h-3" />
                </button>
                <button
                  className="icon-btn !h-6 !w-6"
                  disabled={i === lines.length - 1}
                  title="Move line down"
                  onClick={(e) => {
                    e.stopPropagation()
                    moveLine(i, 1)
                  }}
                >
                  <ArrowDown className="w-3 h-3" />
                </button>
                <button
                  className="icon-btn icon-btn-danger !h-6 !w-6"
                  title="Remove line"
                  onClick={(e) => {
                    e.stopPropagation()
                    removeLine(i)
                  }}
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            </div>

            {/* Text fields */}
            <div className="space-y-2 px-3 pb-3 pt-2.5">
              <div>
                <label className="mb-1 flex items-center justify-between text-[9.5px] font-bold uppercase tracking-[0.12em] text-slate-500">
                  <span className="flex items-center gap-1">
                    <Languages className="w-2.5 h-2.5" /> Bengali
                  </span>
                  <span className="font-mono font-medium normal-case tracking-normal text-slate-600">
                    {(line.bengali || '').length} chars
                  </span>
                </label>
                <textarea
                  value={line.bengali}
                  onChange={(e) => updateLine(i, { bengali: e.target.value })}
                  rows="2"
                  lang="bn"
                  dir="ltr"
                  className="line-textarea font-bengali"
                  placeholder="বাংলা কবিতার লাইন লিখুন…"
                  onClick={(e) => e.stopPropagation()}
                ></textarea>
              </div>

              <div>
                <label className="mb-1 flex items-center justify-between text-[9.5px] font-bold uppercase tracking-[0.12em] text-slate-500">
                  <span>Urdu translation</span>
                  <span className="font-mono font-medium normal-case tracking-normal text-slate-600">
                    {(line.urdu || '').length} chars
                  </span>
                </label>
                <textarea
                  value={line.urdu}
                  onChange={(e) => updateLine(i, { urdu: e.target.value })}
                  rows="2"
                  lang="ur"
                  dir="rtl"
                  className="line-textarea font-urdu !text-right urdu-input"
                  placeholder="اردو ترجمہ لکھیں…"
                  onClick={(e) => e.stopPropagation()}
                ></textarea>
              </div>

              <div>
                <label
                  className="mb-1 flex items-center justify-between text-[9.5px] font-bold uppercase tracking-[0.12em] text-slate-500"
                  htmlFor={`style-${i}`}
                >
                  <span className="flex items-center gap-1">
                    <Mic2 className="w-2.5 h-2.5" /> Delivery style (Gemini TTS)
                  </span>
                </label>
                <input
                  id={`style-${i}`}
                  value={line.style || ''}
                  onChange={(e) => updateLine(i, { style: e.target.value })}
                  type="text"
                  dir="ltr"
                  className="line-textarea !min-h-0 !py-2 font-mono text-[11.5px]"
                  placeholder="e.g. warm, slow storytelling — leave empty for plain TTS"
                  onClick={(e) => e.stopPropagation()}
                />
              </div>
            </div>
          </article>
        ))}

        {/* Add line dashed button below list */}
        {lines.length > 0 && (
          <button
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-line py-2.5 text-[11.5px] font-semibold text-slate-500 transition hover:border-gold/40 hover:bg-gold/5 hover:text-gold"
            onClick={addLine}
          >
            <Plus className="w-3.5 h-3.5" />
            Add another line
          </button>
        )}
      </div>

      {/* Footer hint */}
      <div
        className={`flex shrink-0 items-start gap-2 border-t px-4 py-2.5 text-[10.5px] leading-relaxed ${
          dirty
            ? 'border-amber-400/20 bg-amber-400/5 text-amber-200/80'
            : 'border-line text-slate-500'
        }`}
      >
        {dirty ? (
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-amber-400/80" />
        ) : (
          <Clock3 className="mt-0.5 h-3 w-3 shrink-0 text-slate-600" />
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
              <span className="font-semibold text-slate-400">Generate Voice</span> or{' '}
              <span className="font-semibold text-slate-400">Render</span>.
            </>
          )}
        </p>
      </div>
    </aside>
  )
}
