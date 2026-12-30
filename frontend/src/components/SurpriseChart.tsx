import React from 'react'
import type { IndexedFrame } from '../types'

interface Props {
  frames: IndexedFrame[]
  threshold: number
  activeIndex: number
  onSelect: (idx: number) => void
}

export const SurpriseChart: React.FC<Props> = ({ frames, threshold, activeIndex, onSelect }) => {
  if (!frames.length) return null
  const thrPct = Math.round(threshold * 100)

  return (
    <div className="rounded border border-zinc-800 bg-[#111113] px-3.5 py-2.5">
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[10.5px]">
        <div>
          <span className="font-semibold text-zinc-200">Activity Timeline</span>
          <span className="ml-2 text-zinc-500">
            Threshold <span className="font-mono text-orange-400">{threshold.toFixed(2)}</span> · rule alerts always checked
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[10px] text-zinc-400">
          <span><span className="text-red-500">■</span> Critical</span>
          <span><span className="text-amber-500">■</span> High</span>
          <span><span className="text-blue-500">■</span> Medium</span>
          <span><span className="text-zinc-300">■</span> AI Checked</span>
          <span><span className="text-zinc-700">■</span> Skipped</span>
        </div>
      </div>

      <div className="relative flex h-12 items-end gap-1 pt-1">
        <div
          className="pointer-events-none absolute inset-x-0 z-10 border-t border-dashed border-orange-500/80 transition-all"
          style={{ bottom: `${thrPct}%` }}
        />

        {frames.map((f, idx) => {
          const h = Math.max(10, Math.round(f.surprise_score * 100))
          const isCur = idx === activeIndex
          const bg =
            f.severity === 'critical'
              ? 'bg-red-500'
              : f.severity === 'high'
                ? 'bg-amber-500'
                : f.severity === 'medium'
                  ? 'bg-blue-500'
                  : f.llm_invoked
                    ? 'bg-zinc-300'
                    : 'bg-zinc-700'
          return (
            <button
              key={f.id}
              onClick={() => onSelect(idx)}
              aria-label={`Jump to frame ${f.frame_number} at ${f.timestamp}`}
              title={`Frame #${f.frame_number} (${f.timestamp}) — ${f.llm_invoked ? 'Analyzed by AI' : 'Skipped (quiet)'} · Activity ${f.surprise_score.toFixed(2)}${f.severity !== 'none' ? ` · ${f.severity.toUpperCase()}` : ''}`}
              className={`relative flex-1 rounded-t-[2px] transition-all ${bg} ${
                isCur ? 'ring-2 ring-orange-400 brightness-125' : 'opacity-85 hover:opacity-100'
              }`}
              style={{ height: `${h}%` }}
            />
          )
        })}
      </div>

      <div className="mt-1 flex items-center justify-between font-mono text-[9.5px] text-zinc-500">
        <span>{frames[0].timestamp.slice(0, 5)} (#1)</span>
        <span>{frames[frames.length - 1].timestamp.slice(0, 5)} (#{frames.length})</span>
      </div>
    </div>
  )
}
