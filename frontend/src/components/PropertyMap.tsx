import React from 'react'
import type { AlertRecord, IndexedFrame } from '../types'

interface Props {
  frames: IndexedFrame[]
  alerts: AlertRecord[]
  activeFrameIndex: number
  onSelectFrame: (idx: number) => void
}

const ZONE_LAYOUT: Record<
  string,
  { x: number; y: number; w: number; h: number; label: string; cx: number; cy: number }
> = {
  north_perimeter: { x: 40, y: 24, w: 520, h: 52, label: 'NORTH PERIMETER FENCE', cx: 300, cy: 58 },
  loading_dock: { x: 56, y: 100, w: 165, h: 90, label: 'LOADING DOCK', cx: 138, cy: 156 },
  warehouse: { x: 246, y: 100, w: 190, h: 96, label: 'WAREHOUSE', cx: 341, cy: 158 },
  garage: { x: 456, y: 106, w: 104, h: 112, label: 'GARAGE', cx: 508, cy: 170 },
  courtyard: { x: 160, y: 214, w: 270, h: 92, label: 'COURTYARD', cx: 295, cy: 268 },
  main_gate: { x: 200, y: 326, w: 190, h: 52, label: 'MAIN GATE', cx: 295, cy: 360 },
}

const SEV_COLOR: Record<string, string> = {
  critical: '#ef4444',
  high: '#f59e0b',
  medium: '#3b82f6',
  low: '#22c55e',
  none: '#52525b',
}

export const PropertyMap: React.FC<Props> = ({ frames, alerts, activeFrameIndex, onSelectFrame }) => {
  const active = frames[activeFrameIndex] || frames[0]

  const pathPoints = frames.map((fr, idx) => {
    const z = ZONE_LAYOUT[fr.zone] || ZONE_LAYOUT.courtyard
    const ox = ((idx % 5) - 2) * 14
    const oy = (((idx * 3) % 5) - 2) * 3 + (z.h <= 56 ? 4 : 6)
    return { x: z.cx + ox, y: z.cy + oy, fr, idx }
  })

  const polyStr = pathPoints.slice(0, activeFrameIndex + 1).map((p) => `${p.x},${p.y}`).join(' ')
  const dronePos = pathPoints[activeFrameIndex] || { x: 295, y: 268 }
  const alertsByZone = new Map<string, AlertRecord>()
  alerts.forEach((a) => {
    const prev = alertsByZone.get(a.zone)
    const rank = { low: 1, medium: 2, high: 3, critical: 4 }
    if (!prev || rank[a.severity] > rank[prev.severity]) {
      alertsByZone.set(a.zone, a)
    }
  })

  return (
    <div id="map-panel" className="relative overflow-hidden rounded border border-zinc-800 bg-[#0d0d0f]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 bg-[#111113] px-3 py-1.5 text-[10px]">
        <div className="flex items-center gap-2 font-mono uppercase tracking-wider text-zinc-200">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
          <span>Site Map · DRONE-ALPHA-01</span>
        </div>
        {active && (
          <div className="flex flex-wrap items-center gap-x-2 font-mono text-[10px] text-zinc-400">
            <span className="whitespace-nowrap">
              {active.telemetry.lat.toFixed(5)}, {active.telemetry.lon.toFixed(5)}
            </span>
            <span className="whitespace-nowrap">
              ALT <span className="text-zinc-100">{active.telemetry.altitude_m.toFixed(0)}m</span>
            </span>
            <span className="whitespace-nowrap">
              BAT{' '}
              <span className={active.telemetry.battery_pct < 25 ? 'text-red-400' : 'text-emerald-400'}>
                {active.telemetry.battery_pct.toFixed(0)}%
              </span>
            </span>
          </div>
        )}
      </div>

      <svg viewBox="0 0 600 392" className="max-h-[268px] w-full bg-[#0a0a0c]">
        <defs>
          <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">
            <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#18181b" strokeWidth="1" />
          </pattern>
        </defs>
        <rect width="600" height="392" fill="url(#grid)" />

        {/* Property outer perimeter */}
        <rect
          x="26"
          y="16"
          width="548"
          height="368"
          rx="4"
          fill="none"
          stroke="#27272a"
          strokeDasharray="6 4"
          strokeWidth="1.5"
        />

        {/* Corner crosshair ticks */}
        {[
          [26, 16],
          [574, 16],
          [26, 384],
          [574, 384],
        ].map(([cx, cy], i) => (
          <g key={i} stroke="#52525b" strokeWidth="1">
            <line x1={cx - 4} y1={cy} x2={cx + 4} y2={cy} />
            <line x1={cx} y1={cy - 4} x2={cx} y2={cy + 4} />
          </g>
        ))}

        {/* Zone shapes */}
        {Object.entries(ZONE_LAYOUT).map(([key, z]) => {
          const isActive = active?.zone === key
          const zAlert = alertsByZone.get(key)
          const stroke = zAlert ? SEV_COLOR[zAlert.severity] : isActive ? '#f97316' : '#3f3f46'
          const fill = zAlert
            ? `${SEV_COLOR[zAlert.severity]}14`
            : isActive
              ? 'rgba(249,115,22,0.08)'
              : 'rgba(24,24,27,0.72)'
          return (
            <g key={key}>
              <rect
                x={z.x}
                y={z.y}
                width={z.w}
                height={z.h}
                rx="3"
                fill={fill}
                stroke={stroke}
                strokeWidth={isActive || zAlert ? 1.5 : 1}
              />
              {zAlert && (
                <g transform={`translate(${z.x + z.w - 14}, ${z.y + 14})`}>
                  <circle r="6" fill={SEV_COLOR[zAlert.severity]} opacity="0.22">
                    <animate attributeName="r" values="5;10;5" dur="2s" repeatCount="indefinite" />
                  </circle>
                  <circle r="3.5" fill={SEV_COLOR[zAlert.severity]} />
                </g>
              )}
            </g>
          )
        })}

        {/* Dock icon */}
        <g transform="translate(88, 308)">
          <rect x="-18" y="-11" width="36" height="22" rx="2" fill="#18181b" stroke="#52525b" strokeWidth="1" />
          <text
            x="0"
            y="3"
            textAnchor="middle"
            fontSize="7.5"
            fill="#d4d4d8"
            fontWeight="600"
            fontFamily="JetBrains Mono, ui-monospace, monospace"
          >
            DOCK
          </text>
        </g>

        {/* Flight path trail (drawn BELOW zone labels so text is always crisp & readable) */}
        {polyStr && (
          <polyline
            points={polyStr}
            fill="none"
            stroke="#f97316"
            strokeWidth="1.5"
            strokeOpacity="0.65"
            strokeDasharray="4 3"
          />
        )}

        {/* Clickable frame waypoints */}
        {pathPoints.map((p) => {
          const isCur = p.idx === activeFrameIndex
          const col = SEV_COLOR[p.fr.severity] || '#71717a'
          return (
            <circle
              key={p.fr.id}
              cx={p.x}
              cy={p.y}
              r={isCur ? 4.5 : p.fr.severity !== 'none' ? 3.5 : 2.3}
              fill={isCur ? '#f97316' : p.fr.severity !== 'none' ? col : '#52525b'}
              className="cursor-pointer"
              onClick={() => onSelectFrame(p.idx)}
            >
              <title>
                Frame #{p.fr.frame_number} ({p.fr.timestamp}): {p.fr.log_line}
              </title>
            </circle>
          )
        })}

        {/* Zone labels rendered ABOVE path with subtle backing pills */}
        {Object.entries(ZONE_LAYOUT).map(([key, z]) => {
          const isActive = active?.zone === key
          const zAlert = alertsByZone.get(key)
          const pillW = Math.min(z.w - 30, z.label.length * 6.4 + 12)
          const labelColor = isActive ? '#fdba74' : zAlert ? SEV_COLOR[zAlert.severity] : '#a1a1aa'
          return (
            <g key={`${key}-lbl`} className="pointer-events-none">
              <rect
                x={z.x + 6}
                y={z.y + 5}
                width={pillW}
                height={14}
                rx="2"
                fill="#0a0a0c"
                fillOpacity="0.82"
              />
              <text
                x={z.x + 12}
                y={z.y + 15}
                textAnchor="start"
                fontSize="8.5"
                fontWeight="600"
                letterSpacing="0.8"
                fontFamily="JetBrains Mono, ui-monospace, monospace"
                fill={labelColor}
              >
                {z.label}
              </text>
            </g>
          )
        })}

        {/* Active Drone marker */}
        <g transform={`translate(${dronePos.x}, ${dronePos.y})`}>
          <circle r="12" fill="#f97316" opacity="0.14">
            <animate attributeName="r" values="9;17;9" dur="2.2s" repeatCount="indefinite" />
          </circle>
          <circle r="6" fill="#18181b" stroke="#f97316" strokeWidth="1.8" />
          <circle r="2" fill="#f97316" />
        </g>
      </svg>

      {/* Compact legend bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-zinc-800/80 bg-[#0d0d0f] px-3 py-1 text-[10px] text-zinc-400">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-red-500" /> Critical zone
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-amber-500" /> High
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-blue-500" /> Medium
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-0.5 w-3 border-t border-dashed border-orange-500" /> Flight path
          </span>
        </div>
        <span className="text-zinc-500">Click any dot to jump</span>
      </div>
    </div>
  )
}
