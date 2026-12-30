import React from 'react'
import type { IndexedFrame, Severity } from '../types'

interface Props {
  frame: IndexedFrame
  surpriseThreshold: number
  zoneLabel: string
  escalatedFrom?: Severity | null
}

function isNightTimestamp(ts: string): boolean {
  const h = parseInt(ts.slice(0, 2), 10)
  return !Number.isNaN(h) && (h >= 22 || h < 5)
}

export const DroneHud: React.FC<Props> = ({ frame, surpriseThreshold, zoneLabel, escalatedFrom }) => {
  const isIR = isNightTimestamp(frame.timestamp)
  const heading = Math.round(frame.telemetry.heading_deg) % 360

  return (
    <div className="overflow-hidden rounded border border-zinc-800 bg-[#111113]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 bg-[#0d0d0f] px-3.5 py-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="h-2 w-2 shrink-0 rounded-full"
            style={{
              backgroundColor:
                frame.severity === 'critical'
                  ? '#ef4444'
                  : frame.severity === 'high'
                    ? '#f59e0b'
                    : frame.severity === 'medium'
                      ? '#3b82f6'
                      : '#22c55e',
            }}
          />
          <span className="font-semibold text-zinc-100">
            What the Drone Sees — Frame #{frame.frame_number}
          </span>
          <span className="text-zinc-500">·</span>
          <span className="font-mono text-zinc-300">{frame.timestamp}</span>
          <span className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 text-[10px] uppercase text-zinc-300">
            {zoneLabel}
          </span>
          {escalatedFrom && (
            <span className="rounded border border-red-500/40 bg-red-500/15 px-1.5 py-0.5 text-[9.5px] font-semibold uppercase text-red-300">
              {escalatedFrom} → {frame.severity}
            </span>
          )}
        </div>

        <span
          className={`rounded border px-2 py-0.5 text-[10px] font-medium ${
            frame.llm_invoked
              ? 'border-orange-500/40 bg-orange-500/10 text-orange-300'
              : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
          }`}
        >
          {frame.llm_invoked
            ? `Analyzed by AI (activity ${frame.surprise_score.toFixed(2)} ≥ ${surpriseThreshold.toFixed(2)})`
            : `Skipped to save cost (activity ${frame.surprise_score.toFixed(2)} < ${surpriseThreshold.toFixed(2)})`}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-3 p-3.5 sm:grid-cols-12">
        {/* Left: Compact Visual Indicator */}
        <div
          className="flex min-h-[112px] flex-col justify-between rounded border border-zinc-800 px-3 py-2 text-center sm:col-span-5"
          style={{
            background: isIR
              ? 'radial-gradient(circle at 50% 45%, #18181b 0%, #09090b 80%)'
              : 'radial-gradient(circle at 50% 45%, #202024 0%, #0c0c0e 80%)',
          }}
        >
          <div className="flex items-center justify-between gap-2 font-mono text-[9px] text-zinc-400">
            <span className="uppercase">{isIR ? 'Night Thermal' : 'Daylight Cam'}</span>
            <span className="whitespace-nowrap">HDG {String(heading).padStart(3, '0')}°</span>
          </div>

          <div className="my-2 flex flex-wrap items-center justify-center gap-2">
            {frame.entities.length === 0 ? (
              <div className="rounded border border-zinc-700/70 bg-black/50 px-3 py-1.5 text-[11px] text-zinc-300">
                All clear — nothing unusual detected
              </div>
            ) : (
              frame.entities.slice(0, 2).map((ent) => {
                const boxCol =
                  frame.severity === 'critical'
                    ? '#ef4444'
                    : ent.visit_count >= 2 || frame.severity === 'high'
                      ? '#f59e0b'
                      : '#e4e4e7'
                return (
                  <div
                    key={ent.entity_key}
                    className="relative min-w-[112px] px-3 py-1.5 text-center"
                    style={{ backgroundColor: 'rgba(0,0,0,0.5)' }}
                  >
                    <span className="absolute left-0 top-0 h-2 w-2 border-l-2 border-t-2" style={{ borderColor: boxCol }} />
                    <span className="absolute right-0 top-0 h-2 w-2 border-r-2 border-t-2" style={{ borderColor: boxCol }} />
                    <span className="absolute bottom-0 left-0 h-2 w-2 border-b-2 border-l-2" style={{ borderColor: boxCol }} />
                    <span className="absolute bottom-0 right-0 h-2 w-2 border-b-2 border-r-2" style={{ borderColor: boxCol }} />
                    <div className="text-[11px] font-semibold" style={{ color: boxCol }}>
                      {ent.label}
                    </div>
                    <div className="text-[10px] text-zinc-400">
                      {ent.action}
                      {ent.visit_count >= 2 ? ` · seen ${ent.visit_count}×` : ''}
                    </div>
                  </div>
                )
              })
            )}
          </div>

          <div className="flex flex-wrap items-center justify-center gap-x-2 gap-y-0.5 font-mono text-[9.5px] text-zinc-400">
            <span className="whitespace-nowrap">Alt {frame.telemetry.altitude_m.toFixed(0)}m</span>
            <span className="whitespace-nowrap">Speed {frame.telemetry.speed_mps.toFixed(1)} m/s</span>
            <span className="whitespace-nowrap">
              Battery{' '}
              <span className={frame.telemetry.battery_pct < 25 ? 'font-semibold text-red-400' : 'text-emerald-400'}>
                {frame.telemetry.battery_pct.toFixed(0)}%
              </span>
            </span>
          </div>
        </div>

        {/* Right: Plain-English Explanation */}
        <div className="flex flex-col justify-between space-y-2 sm:col-span-7">
          <div>
            <div className="text-[10px] font-medium uppercase tracking-wider text-zinc-500">
              Camera description
            </div>
            <p className="mt-0.5 text-xs leading-relaxed text-zinc-100">{frame.description}</p>
          </div>

          <div className="rounded border border-zinc-800/80 bg-[#0d0d0f] px-2.5 py-2 text-[11px] leading-relaxed text-zinc-300">
            <span className="mr-1.5 font-semibold text-orange-400">AI Decision:</span>
            {frame.enriched_caption}
          </div>

          {frame.objects.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
              <span className="text-zinc-500">
                {frame.llm_invoked ? 'AI-verified tags:' : 'Edge pre-scan tags:'}
              </span>
              {frame.objects.map((o) => (
                <span key={o} className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 text-zinc-300">
                  {o}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
