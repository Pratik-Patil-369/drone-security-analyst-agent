import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Bot,
  Check,
  Cpu,
  Database,
  Layers,
  Pause,
  Play,
  PlusCircle,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Zap,
} from 'lucide-react'
import { api } from './api'
import { DroneHud } from './components/DroneHud'
import { PropertyMap } from './components/PropertyMap'
import { SurpriseChart } from './components/SurpriseChart'
import type {
  IndexedFrame,
  QAResponse,
  ScenarioAnalysisResult,
  ScenarioMeta,
  Severity,
} from './types'

type RightTab = 'alerts' | 'frames' | 'episodes' | 'qa' | 'inject'

const SEV_BADGE: Record<Severity, string> = {
  critical: 'bg-red-500/15 text-red-400 border-red-500/40',
  high: 'bg-amber-500/15 text-amber-400 border-amber-500/40',
  medium: 'bg-blue-500/15 text-blue-400 border-blue-500/40',
  low: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/40',
  none: 'bg-zinc-800/80 text-zinc-400 border-zinc-700',
}

const SEV_STRIPE: Record<Severity, string> = {
  critical: 'border-l-red-500',
  high: 'border-l-orange-500',
  medium: 'border-l-blue-500',
  low: 'border-l-emerald-500',
  none: 'border-l-zinc-700',
}

const SEV_ICON_TILE: Record<Severity, string> = {
  critical: 'bg-red-500/90 text-white border-red-400/50',
  high: 'bg-orange-500/90 text-zinc-950 border-orange-400/50',
  medium: 'bg-blue-500/20 text-blue-300 border-blue-500/40',
  low: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
  none: 'bg-zinc-800 text-zinc-400 border-zinc-700',
}

const ZONE_OPTIONS = [
  { id: 'main_gate', label: 'Main Gate' },
  { id: 'garage', label: 'Garage' },
  { id: 'courtyard', label: 'Courtyard' },
  { id: 'warehouse', label: 'Warehouse' },
  { id: 'loading_dock', label: 'Loading Dock' },
  { id: 'north_perimeter', label: 'North Perimeter Fence' },
]

const ZONE_LABELS: Record<string, string> = Object.fromEntries(ZONE_OPTIONS.map((z) => [z.id, z.label]))

const OBJECT_OPTIONS = [
  { value: '', label: 'All Objects' },
  { value: 'person', label: 'Person' },
  { value: 'intruder', label: 'Intruder' },
  { value: 'truck', label: 'Truck' },
  { value: 'van', label: 'Van' },
  { value: 'suv', label: 'SUV' },
  { value: 'sedan', label: 'Sedan' },
  { value: 'dog', label: 'Dog' },
  { value: 'forklift', label: 'Forklift' },
  { value: 'backpack', label: 'Backpack' },
]

function formatZone(zone: string): string {
  return ZONE_LABELS[zone] || zone.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

function addMinutes(ts: string, mins: number): string {
  const m = ts.match(/^(\d{2}):(\d{2})(?::(\d{2}))?$/)
  if (!m) return '18:15:00'
  const total = (Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3] || 0) + mins * 60) % 86400
  const hh = String(Math.floor(total / 3600)).padStart(2, '0')
  const mm = String(Math.floor((total % 3600) / 60)).padStart(2, '0')
  const ss = String(total % 60).padStart(2, '0')
  return `${hh}:${mm}:${ss}`
}

export default function App() {
  const [scenarios, setScenarios] = useState<ScenarioMeta[]>([])
  const [activeId, setActiveId] = useState<string>('full_24h')
  const [data, setData] = useState<ScenarioAnalysisResult | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [slowLoad, setSlowLoad] = useState<boolean>(false)
  const [error, setError] = useState<string>('')
  const [threshold, setThreshold] = useState<number>(0.45)

  const [frameIdx, setFrameIdx] = useState<number>(0)
  const [playing, setPlaying] = useState<boolean>(false)
  const [tab, setTab] = useState<RightTab>('alerts')
  const [ackedIds, setAckedIds] = useState<Set<string>>(new Set())

  // Hybrid Search State
  const [qText, setQText] = useState<string>('')
  const [qZone, setQZone] = useState<string>('')
  const [qSeverity, setQSeverity] = useState<string>('')
  const [qObject, setQObject] = useState<string>('')
  const [searchResults, setSearchResults] = useState<IndexedFrame[] | null>(null)

  // Q&A State
  const [qaInput, setQaInput] = useState<string>('')
  const [qaLoading, setQaLoading] = useState<boolean>(false)
  const [qaHistory, setQaHistory] = useState<QAResponse[]>([])

  // Custom Frame Injector State
  const [injDesc, setInjDesc] = useState<string>('Blue Ford F150 returning to main gate.')
  const [injZone, setInjZone] = useState<string>('main_gate')
  const [injTime, setInjTime] = useState<string>('18:15:00')
  const [injBattery, setInjBattery] = useState<number>(68)
  const [injecting, setInjecting] = useState<boolean>(false)

  useEffect(() => {
    const slowTimer = window.setTimeout(() => setSlowLoad(true), 3000)
    api
      .listScenarios()
      .then((list) => {
        setScenarios(list)
        if (list.length > 0) loadScenario(list[0].id)
      })
      .catch((err) => {
        setError(String(err))
        setLoading(false)
      })
      .finally(() => window.clearTimeout(slowTimer))
  }, [])

  const applyDefaultInjectFromData = (res: ScenarioAnalysisResult) => {
    const last = res.frames[res.frames.length - 1]
    if (last) {
      setInjTime(addMinutes(last.timestamp, 5))
      setInjBattery(Math.max(15, Math.round(last.telemetry.battery_pct)))
    }
  }

  const loadScenario = async (id: string, force = false, thr = threshold) => {
    setLoading(true)
    setError('')
    setPlaying(false)
    setSearchResults(null)
    setQText('')
    setQZone('')
    setQSeverity('')
    setQObject('')
    setQaHistory([])
    setAckedIds(new Set())
    setTab('alerts')
    try {
      const res = force ? await api.analyzeScenario(id, thr) : await api.getScenario(id)
      setActiveId(id)
      setData(res)
      setFrameIdx(0)
      applyDefaultInjectFromData(res)
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }

  // Auto-reanalyze when the user moves the AI sensitivity slider
  const isFirstThreshold = useRef(true)
  useEffect(() => {
    if (isFirstThreshold.current) {
      isFirstThreshold.current = false
      return
    }
    const timer = window.setTimeout(() => {
      api
        .analyzeScenario(activeId, threshold)
        .then((res) => setData(res))
        .catch((err) => setError(String(err)))
    }, 200)
    return () => window.clearTimeout(timer)
  }, [threshold, activeId])

  // Timeline playback
  useEffect(() => {
    if (!playing || !data?.frames.length) return
    const timer = window.setInterval(() => {
      setFrameIdx((prev) => {
        if (prev + 1 >= data.frames.length) {
          setPlaying(false)
          return prev
        }
        return prev + 1
      })
    }, 1100)
    return () => window.clearInterval(timer)
  }, [playing, data])

  const activeFrame = data?.frames[frameIdx] || null

  const activeEscalation = useMemo(() => {
    if (!data || !activeFrame) return null
    const a = data.alerts.find(
      (al) =>
        al.escalated_from &&
        activeFrame.frame_number >= al.frame_number &&
        activeFrame.frame_number <= (al.end_frame_number ?? al.frame_number),
    )
    return a?.escalated_from ?? null
  }, [data, activeFrame])

  const displayedFrames = useMemo(() => {
    if (searchResults !== null) return searchResults
    return data?.frames || []
  }, [searchResults, data])

  const runSearch = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!activeId) return
    try {
      const res = await api.searchFrames({
        scenario_id: activeId,
        q: qText.trim(),
        zone: qZone,
        severity: qSeverity,
        object_type: qObject,
      })
      setSearchResults(res)
      setTab('frames')
    } catch (err) {
      setError(String(err))
    }
  }

  const clearSearch = () => {
    setQText('')
    setQZone('')
    setQSeverity('')
    setQObject('')
    setSearchResults(null)
  }

  const jumpToFrameNumber = (frameNum: number, scrollIfStacked = false) => {
    if (!data) return
    const idx = data.frames.findIndex((f) => f.frame_number === frameNum)
    if (idx >= 0) {
      setFrameIdx(idx)
      setPlaying(false)
      if (scrollIfStacked && window.innerWidth < 1280) {
        document.getElementById('map-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }
    }
  }

  const toggleAck = (id: string) => {
    setAckedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const submitQA = async (questionOverride?: string) => {
    const q = (questionOverride ?? qaInput).trim()
    if (!q || !activeId) return
    setQaLoading(true)
    setTab('qa')
    try {
      const resp = await api.askQA(activeId, q)
      setQaHistory((prev) => [resp, ...prev])
      if (!questionOverride) setQaInput('')
    } catch (err) {
      setError(String(err))
    } finally {
      setQaLoading(false)
    }
  }

  const handleInject = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!injDesc.trim()) return
    setInjecting(true)
    try {
      const res = await api.injectFrame(activeId, {
        description: injDesc.trim(),
        zone: injZone,
        timestamp: injTime.trim() || '18:15:00',
        altitude_m: 22,
        battery_pct: injBattery,
        link_quality_pct: injBattery < 20 ? 70 : 96,
        speed_mps: 1.5,
      })
      setData(res)
      setFrameIdx(res.frames.length - 1)
      applyDefaultInjectFromData(res)
      setSearchResults(null)
      setTab('alerts')
    } catch (err) {
      setError(String(err))
    } finally {
      setInjecting(false)
    }
  }

  const handleReset = async () => {
    setLoading(true)
    try {
      const res = await api.resetScenario(activeId)
      setData(res)
      setFrameIdx(0)
      applyDefaultInjectFromData(res)
      setSearchResults(null)
      setAckedIds(new Set())
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }

  const applyPreset = (preset: 'truck' | 'intruder' | 'battery') => {
    const lastTs = data?.frames[data.frames.length - 1]?.timestamp || '18:10:00'
    if (preset === 'truck') {
      setInjDesc('Blue Ford F150 returning to garage bay two.')
      setInjZone('garage')
      setInjTime(addMinutes(lastTs, 15))
      setInjBattery(64)
    } else if (preset === 'intruder') {
      setInjDesc('Intruder climbing north perimeter fence with a crowbar.')
      setInjZone('north_perimeter')
      setInjTime('02:45:00')
      setInjBattery(82)
    } else {
      setInjDesc('Empty courtyard routine sweep, nominal visibility.')
      setInjZone('courtyard')
      setInjTime(addMinutes(lastTs, 5))
      setInjBattery(14)
    }
  }

  const entities = data ? Object.values(data.entity_memory) : []
  const noiseRemoved = data
    ? Math.max(0, data.metrics.baseline_comparison.stateless_alerts_without_dedup - data.alerts.length)
    : 0

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100">
      {/* Header: sticky only on wide screens so narrow wrapped headers never cover the map */}
      <header className="z-20 border-b border-zinc-800 bg-[#09090b]/95 backdrop-blur xl:sticky xl:top-0">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 py-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded border border-orange-500/40 bg-orange-500/10 text-orange-400">
              <ShieldAlert className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-[10px] font-semibold uppercase tracking-widest text-orange-400">
                  FlytBase
                </span>
                <span className="text-zinc-700">·</span>
                <h1 className="text-sm font-semibold tracking-tight text-zinc-100">
                  Drone Security Analyst
                </h1>
              </div>
              <p className="text-[11px] text-zinc-400">
                Surprise-gated patrol analysis, cross-frame memory, and deterministic security alerts
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 rounded border border-zinc-800 bg-[#111113] px-2 py-1 text-[10.5px] text-emerald-400">
              <Cpu className="h-3 w-3" />
              {data?.metrics.mode === 'gemini' ? 'Gemini 2.5 Flash Active' : 'Local Rules + Fallback'}
            </span>
            <label
              htmlFor="threshold-slider"
              className="flex items-center gap-2 rounded border border-zinc-800 bg-[#111113] px-2.5 py-1 text-[11px] text-zinc-300"
              title="Higher skips more quiet frames to save AI cost. Real rule alerts are ALWAYS checked."
            >
              <span className="whitespace-nowrap">Skip quiet frames:</span>
              <input
                id="threshold-slider"
                name="surprise_threshold"
                type="range"
                min={0}
                max={0.9}
                step={0.05}
                value={threshold}
                onChange={(e) => setThreshold(parseFloat(e.target.value))}
                className="w-20"
              />
              <span className="w-7 font-mono text-[11px] font-semibold text-orange-400">{threshold.toFixed(2)}</span>
            </label>
            <button
              onClick={handleReset}
              className="inline-flex items-center gap-1 rounded border border-zinc-800 bg-[#111113] px-2.5 py-1 text-[11px] text-zinc-300 transition hover:bg-zinc-800"
              title="Reset scenario and clear any simulated test frames"
            >
              <RefreshCw className="h-3 w-3" /> Reset
            </button>
          </div>
        </div>

        {/* Scenario Switcher: label pinned outside horizontal scroll strip */}
        <div className="mx-auto flex max-w-[1440px] items-center gap-2 border-t border-zinc-900 px-4 py-1.5">
          <span className="shrink-0 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            1. Scenario:
          </span>
          <div className="relative min-w-0 flex-1">
            <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5 pr-6">
              {scenarios.map((sc) => {
                const active = sc.id === activeId
                return (
                  <button
                    key={sc.id}
                    onClick={() => loadScenario(sc.id)}
                    className={`shrink-0 rounded border px-2.5 py-1 text-left text-[11px] transition ${
                      active
                        ? 'border-orange-500/60 bg-orange-500/15 font-medium text-zinc-100'
                        : 'border-zinc-800 bg-[#111113] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                    }`}
                  >
                    <span>{sc.name}</span>
                    <span className="ml-1.5 font-mono text-[10px] text-zinc-500">{sc.frame_count}</span>
                  </button>
                )
              })}
            </div>
            <div className="pointer-events-none absolute inset-y-0 right-0 w-8 bg-gradient-to-l from-[#09090b] to-transparent" />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] space-y-2.5 px-4 pb-5 pt-2.5">
        {error && (
          <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-xs text-red-300">
            API Error: {error}
          </div>
        )}

        {/* Plain-English Patrol Summary */}
        {data && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-zinc-800 bg-[#111113] px-3.5 py-2">
            <p className="text-xs text-zinc-100">
              <span className="mr-2 font-semibold text-orange-400">Summary:</span>
              {data.summary}
            </p>
            <span className="text-[10.5px] text-zinc-500">
              {data.alerts.length > 0 ? (
                <>
                  2. Press <strong className="text-zinc-300">Play</strong> or click any <strong className="text-zinc-300">Alert</strong> to jump straight to it
                </>
              ) : (
                <>
                  2. All clear — press <strong className="text-zinc-300">Play</strong> or open <strong className="text-zinc-300">Ask AI</strong> to inspect this patrol
                </>
              )}
            </span>
          </div>
        )}

        {/* 4 Concise Stats */}
        {data && (
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <div className="flex items-center justify-between gap-2 rounded border border-zinc-800 bg-[#111113] px-3 py-2">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium text-zinc-300">
                  <Database className="h-3.5 w-3.5 shrink-0 text-zinc-500" /> Frames Recorded
                </div>
                <div className="truncate text-[10.5px] text-zinc-500">
                  {data.metrics.llm_frames_processed} AI checked · {data.metrics.edge_skipped_frames} skipped
                </div>
              </div>
              <div className="shrink-0 font-mono text-xl font-semibold text-zinc-100">{data.metrics.total_frames}</div>
            </div>

            <div className="flex items-center justify-between gap-2 rounded border border-zinc-800 bg-[#111113] px-3 py-2">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium text-zinc-300">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-red-500" /> Security Alerts
                </div>
                <div className="truncate text-[10.5px] text-zinc-500">
                  {noiseRemoved > 0
                    ? `${noiseRemoved} duplicate ${noiseRemoved === 1 ? 'alert' : 'alerts'} merged`
                    : 'Zero duplicate spam'}
                </div>
              </div>
              <div className="shrink-0 font-mono text-xl font-semibold text-zinc-100">{data.alerts.length}</div>
            </div>

            <div className="flex items-center justify-between gap-2 rounded border border-zinc-800 bg-[#111113] px-3 py-2">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium text-zinc-300">
                  <Zap className="h-3.5 w-3.5 shrink-0 text-emerald-500" /> Token Savings
                </div>
                <div
                  className="truncate text-[10.5px] text-zinc-500"
                  title="340 tok/checked frame, 18 tok/skipped edge summary"
                >
                  {data.metrics.estimated_cascade_tokens.toLocaleString()} vs{' '}
                  {data.metrics.estimated_naive_tokens.toLocaleString()} tok
                </div>
              </div>
              <div className="shrink-0 font-mono text-xl font-semibold text-emerald-400">
                {data.metrics.token_savings_pct}%
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 rounded border border-zinc-800 bg-[#111113] px-3 py-2">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium text-zinc-300">
                  <Activity className="h-3.5 w-3.5 shrink-0 text-zinc-500" /> Cost / Drone / Day
                </div>
                <div className="truncate text-[10.5px] text-zinc-500">
                  vs ${data.metrics.naive_cost_per_drone_day_usd.toFixed(2)} naive baseline
                </div>
              </div>
              <div className="shrink-0 font-mono text-xl font-semibold text-zinc-100">
                ${data.metrics.cascade_cost_per_drone_day_usd.toFixed(2)}
              </div>
            </div>
          </div>
        )}

        {loading && !data ? (
          <div className="rounded border border-zinc-800 bg-[#111113] p-10 text-center text-xs text-zinc-400">
            <p>Loading patrol footage and building alert summary...</p>
            {slowLoad && (
              <p className="mt-2 text-[11px] text-zinc-500">
                Waking up free-tier backend server (first load may take ~20–30s)...
              </p>
            )}
          </div>
        ) : (
          data && (
            <div className="grid grid-cols-1 gap-2.5 xl:grid-cols-12 xl:items-stretch">
              {/* Left Column */}
              <div className="space-y-2.5 xl:col-span-7">
                <PropertyMap
                  frames={data.frames}
                  alerts={data.alerts}
                  activeFrameIndex={frameIdx}
                  onSelectFrame={(idx) => {
                    setFrameIdx(idx)
                    setPlaying(false)
                  }}
                />

                {/* Play / Pause Scrubber */}
                <div className="rounded border border-zinc-800 bg-[#111113] px-3 py-2">
                  <div className="flex items-center gap-3">
                    <button
                      onClick={() => {
                        if (frameIdx + 1 >= data.frames.length) setFrameIdx(0)
                        setPlaying((p) => !p)
                      }}
                      className="inline-flex h-7 w-[72px] shrink-0 items-center justify-center gap-1.5 rounded bg-orange-500 px-2.5 text-[11px] font-semibold text-zinc-950 hover:bg-orange-400"
                    >
                      {playing ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                      {playing ? 'Pause' : 'Play'}
                    </button>
                    <input
                      aria-label="Patrol frame scrubber"
                      name="frame_scrubber"
                      type="range"
                      min={0}
                      max={Math.max(0, data.frames.length - 1)}
                      value={frameIdx}
                      onChange={(e) => {
                        setFrameIdx(Number(e.target.value))
                        setPlaying(false)
                      }}
                      className="w-full"
                    />
                    <span className="shrink-0 font-mono text-[11px] text-zinc-300">
                      Frame {frameIdx + 1} / {data.frames.length}
                    </span>
                  </div>
                </div>

                {activeFrame && (
                  <DroneHud
                    frame={activeFrame}
                    surpriseThreshold={threshold}
                    zoneLabel={formatZone(activeFrame.zone)}
                    escalatedFrom={activeEscalation}
                  />
                )}

                <SurpriseChart
                  frames={data.frames}
                  threshold={threshold}
                  activeIndex={frameIdx}
                  onSelect={(idx) => {
                    setFrameIdx(idx)
                    setPlaying(false)
                  }}
                />
              </div>

              {/* Right Column */}
              <div className="flex flex-col overflow-hidden rounded border border-zinc-800 bg-[#111113] xl:col-span-5 xl:h-full">
                <div className="flex flex-wrap gap-1 border-b border-zinc-800 bg-[#0d0d0f] p-1.5 text-[11px]">
                  {(
                    [
                      ['alerts', `Alerts (${data.alerts.length})`, ShieldAlert],
                      ['frames', `Search (${displayedFrames.length})`, Search],
                      ['episodes', `Tracked (${entities.length})`, Layers],
                      ['qa', 'Ask AI', Bot],
                      ['inject', 'Test Frame', PlusCircle],
                    ] as const
                  ).map(([id, label, Icon]) => (
                    <button
                      key={id}
                      onClick={() => setTab(id)}
                      className={`inline-flex shrink-0 items-center gap-1 rounded px-2.5 py-1 font-medium transition ${
                        tab === id
                          ? 'bg-zinc-800 text-zinc-100 ring-1 ring-zinc-700'
                          : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200'
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" /> {label}
                    </button>
                  ))}
                </div>

                <div className="flex-1 overflow-y-auto">
                  {/* TAB: ALERTS */}
                  {tab === 'alerts' && (
                    <div>
                      {data.alerts.length > 0 && (
                        <div className="border-b border-zinc-800/80 bg-[#0d0d0f]/60 px-3 py-1.5 text-[10.5px] text-zinc-500">
                          Click any alert to jump the map &amp; camera to that exact moment.
                        </div>
                      )}
                      {data.alerts.length === 0 ? (
                        <div className="flex flex-col items-center justify-center py-16 text-center">
                          <ShieldCheck className="mb-2 h-8 w-8 text-emerald-500" />
                          <div className="text-sm font-medium text-zinc-200">No Security Alerts</div>
                          <div className="mt-1 max-w-[260px] text-xs text-zinc-500">
                            Everything on this patrol looked normal. Zero false alarms were triggered.
                          </div>
                        </div>
                      ) : (
                        data.alerts.map((a) => {
                          const endFrame = a.end_frame_number ?? a.frame_number
                          const endTs = a.end_timestamp ?? a.timestamp
                          const rangeLabel =
                            endTs !== a.timestamp
                              ? `${a.timestamp.slice(0, 5)}–${endTs.slice(0, 5)}`
                              : a.timestamp.slice(0, 5)
                          const isSelected =
                            activeFrame !== null &&
                            activeFrame.frame_number >= a.frame_number &&
                            activeFrame.frame_number <= endFrame
                          const isAcked = ackedIds.has(a.id)
                          const SevIcon =
                            a.severity === 'critical'
                              ? ShieldAlert
                              : a.severity === 'high'
                                ? AlertTriangle
                                : a.severity === 'medium'
                                  ? Activity
                                  : Zap
                          return (
                            <div
                              key={a.id}
                              className={`flex items-start justify-between gap-2.5 border-b border-l-2 border-b-zinc-800/80 px-3 py-2.5 transition ${SEV_STRIPE[a.severity]} ${
                                isSelected ? 'bg-orange-500/[0.06] ring-1 ring-inset ring-orange-500/30' : 'hover:bg-white/[0.025]'
                              } ${isAcked ? 'opacity-55' : ''}`}
                            >
                              <button
                                type="button"
                                onClick={() => jumpToFrameNumber(a.frame_number, true)}
                                className="flex min-w-0 flex-1 items-start gap-2.5 text-left"
                              >
                                <span
                                  className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded border ${SEV_ICON_TILE[a.severity]}`}
                                  aria-hidden="true"
                                >
                                  <SevIcon className="h-3.5 w-3.5" />
                                </span>
                                <span className="min-w-0 flex-1">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="text-xs font-semibold text-zinc-100">{a.title}</span>
                                  {a.escalated_from && (
                                    <span className="rounded border border-red-500/30 bg-red-500/10 px-1 py-0.2 text-[9px] font-medium uppercase text-red-300">
                                      {a.escalated_from} → {a.severity}
                                    </span>
                                  )}
                                </div>
                                <div className="mt-0.5 font-mono text-[10px] text-zinc-500">
                                  {rangeLabel} ·{' '}
                                  {endFrame !== a.frame_number
                                    ? `Frames #${a.frame_number}–#${endFrame}`
                                    : `Frame #${a.frame_number}`}
                                  {a.deduplicated && (
                                    <span className="ml-1.5 font-sans text-emerald-400">· grouped (no spam)</span>
                                  )}
                                </div>
                                <p className="mt-1 text-[11px] leading-snug text-zinc-300">{a.message}</p>
                                <p className="mt-1 text-[11px] leading-snug text-zinc-200">
                                  <span className="font-semibold text-orange-400">Action: </span>
                                  {a.recommendation}
                                </p>
                                </span>
                              </button>

                              <div className="flex shrink-0 flex-col items-end gap-1.5">
                                <span
                                  className={`rounded border px-1.5 py-0.5 text-[9.5px] font-semibold uppercase ${SEV_BADGE[a.severity]}`}
                                >
                                  {a.severity}
                                </span>
                                <button
                                  type="button"
                                  onClick={() => toggleAck(a.id)}
                                  className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[9.5px] font-medium transition ${
                                    isAcked
                                      ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                                      : 'border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-white'
                                  }`}
                                  title={isAcked ? 'Undo acknowledgment' : 'Acknowledge alert'}
                                >
                                  {isAcked ? (
                                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                                  ) : (
                                    <Check className="h-2.5 w-2.5" />
                                  )}
                                  {isAcked ? 'Acked' : 'Ack'}
                                </button>
                              </div>
                            </div>
                          )
                        })
                      )}
                    </div>
                  )}

                  {/* TAB: SEARCH FRAMES */}
                  {tab === 'frames' && (
                    <div className="space-y-2.5 p-2.5">
                      <form onSubmit={runSearch} className="space-y-2 rounded border border-zinc-800 bg-[#0d0d0f] p-2.5">
                        <div className="flex gap-1.5">
                          <input
                            id="search-q"
                            name="search_q"
                            aria-label="Search patrol footage"
                            value={qText}
                            onChange={(e) => setQText(e.target.value)}
                            placeholder='Search ("truck", "F-150", "midnight", "fence")'
                            className="w-full rounded border border-zinc-800 bg-[#111113] px-2.5 py-1.5 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-orange-500/60 focus:outline-none"
                          />
                          <button
                            type="submit"
                            className="rounded bg-orange-500 px-3 py-1.5 text-[11px] font-semibold text-zinc-950 hover:bg-orange-400"
                          >
                            Search
                          </button>
                          {searchResults !== null && (
                            <button
                              type="button"
                              onClick={clearSearch}
                              className="rounded border border-zinc-700 px-2 py-1 text-[11px] text-zinc-300 hover:bg-zinc-800"
                            >
                              Clear
                            </button>
                          )}
                        </div>
                        <div className="grid grid-cols-3 gap-1.5 text-[11px]">
                          <select
                            id="search-zone"
                            name="search_zone"
                            aria-label="Filter by zone"
                            value={qZone}
                            onChange={(e) => setQZone(e.target.value)}
                            className="rounded border border-zinc-800 bg-[#111113] px-2 py-1 text-zinc-300"
                          >
                            <option value="">All Zones</option>
                            {ZONE_OPTIONS.map((z) => (
                              <option key={z.id} value={z.id}>{z.label}</option>
                            ))}
                          </select>
                          <select
                            id="search-severity"
                            name="search_severity"
                            aria-label="Filter by severity"
                            value={qSeverity}
                            onChange={(e) => setQSeverity(e.target.value)}
                            className="rounded border border-zinc-800 bg-[#111113] px-2 py-1 text-zinc-300"
                          >
                            <option value="">All Severity</option>
                            <option value="critical">Critical</option>
                            <option value="high">High</option>
                            <option value="medium">Medium</option>
                            <option value="none">Clear</option>
                          </select>
                          <select
                            id="search-object"
                            name="search_object"
                            aria-label="Filter by object type"
                            value={qObject}
                            onChange={(e) => setQObject(e.target.value)}
                            className="rounded border border-zinc-800 bg-[#111113] px-2 py-1 text-zinc-300"
                          >
                            {OBJECT_OPTIONS.map((o) => (
                              <option key={o.value} value={o.value}>{o.label}</option>
                            ))}
                          </select>
                        </div>
                      </form>

                      {searchResults !== null && (
                        <div className="flex items-center justify-between px-1 text-[10.5px] text-zinc-400">
                          <span>
                            Showing <strong className="text-zinc-200">{displayedFrames.length}</strong> of{' '}
                            {data.frames.length} frames
                          </span>
                          <span className="text-zinc-500">SQLite FTS5 + TF-IDF cosine</span>
                        </div>
                      )}

                      <div className="divide-y divide-zinc-800/80 rounded border border-zinc-800">
                        {displayedFrames.length === 0 ? (
                          <div className="bg-[#0d0d0f] px-3 py-6 text-center text-xs text-zinc-500">
                            No frames matched your filters. Try clearing filters or searching for another object.
                          </div>
                        ) : (
                          displayedFrames.map((f) => (
                            <button
                              key={f.id}
                              onClick={() => jumpToFrameNumber(f.frame_number, true)}
                              className={`w-full px-2.5 py-2 text-left text-[11px] transition ${
                                activeFrame?.frame_number === f.frame_number
                                  ? 'bg-orange-500/[0.06]'
                                  : 'bg-[#0d0d0f] hover:bg-white/[0.025]'
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                                <span className="truncate text-zinc-400">
                                  <span className="text-zinc-200">#{f.frame_number}</span> · {f.timestamp} ·{' '}
                                  {formatZone(f.zone)}
                                </span>
                                <div className="flex shrink-0 items-center gap-1.5">
                                  {f.severity !== 'none' && (
                                    <span className={`rounded border px-1 py-0 text-[9px] font-semibold uppercase ${SEV_BADGE[f.severity]}`}>
                                      {f.severity}
                                    </span>
                                  )}
                                  <span className={f.llm_invoked ? 'font-sans text-zinc-300' : 'font-sans text-zinc-500'}>
                                    {f.llm_invoked ? 'AI Checked' : 'Skipped'}
                                  </span>
                                </div>
                              </div>
                              <div className="mt-0.5 text-zinc-300">{f.log_line}</div>
                            </button>
                          ))
                        )}
                      </div>
                    </div>
                  )}

                  {/* TAB: TRACKED ENTITIES */}
                  {tab === 'episodes' && (
                    <div className="space-y-3 p-2.5">
                      <div>
                        <h3 className="mb-1 text-xs font-semibold text-zinc-200">
                          Entities Remembered ({entities.length})
                        </h3>
                        <p className="mb-2 text-[10.5px] text-zinc-500">
                          Tracks vehicles, people, and animals across the patrol to spot repeat visits and loitering duration.
                        </p>
                        {entities.length === 0 ? (
                          <div className="rounded border border-zinc-800 bg-[#0d0d0f] px-3 py-4 text-center text-xs text-zinc-500">
                            No entities observed in this patrol.
                          </div>
                        ) : (
                          <div className="divide-y divide-zinc-800/80 rounded border border-zinc-800 bg-[#0d0d0f]">
                            {entities.map((ent) => {
                              const firstMatch = data.frames.find((fr) =>
                                fr.entities.some((e) => e.entity_key === ent.entity_key),
                              )
                              const spanText =
                                ent.first_seen === ent.last_seen
                                  ? `Spotted at ${ent.first_seen.slice(0, 5)} · single frame`
                                  : `${ent.first_seen.slice(0, 5)}–${ent.last_seen.slice(0, 5)}${
                                      ent.dwell_seconds > 0 ? ` · ${ent.dwell_seconds}s dwell` : ''
                                    }`
                              return (
                                <button
                                  key={ent.entity_key}
                                  type="button"
                                  onClick={() => firstMatch && jumpToFrameNumber(firstMatch.frame_number, true)}
                                  className="w-full px-2.5 py-2 text-left text-xs transition hover:bg-white/[0.025]"
                                >
                                  <div className="flex items-center justify-between">
                                    <span className="font-medium text-zinc-100">{ent.label}</span>
                                    <span
                                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                        ent.visit_count >= 2
                                          ? 'bg-amber-500/15 text-amber-400'
                                          : 'bg-zinc-800 text-zinc-400'
                                      }`}
                                    >
                                      Seen {ent.visit_count}×
                                    </span>
                                  </div>
                                  <div className="mt-0.5 text-[10.5px] text-zinc-500">
                                    {spanText} · {ent.zones_visited.map(formatZone).join(', ')}
                                  </div>
                                </button>
                              )
                            })}
                          </div>
                        )}
                      </div>

                      <div>
                        <h3 className="mb-1.5 text-xs font-semibold text-zinc-200">
                          Grouped Event Timeline ({data.episodes.length})
                        </h3>
                        <div className="divide-y divide-zinc-800/80 rounded border border-zinc-800 bg-[#0d0d0f]">
                          {data.episodes.map((ep) => (
                            <button
                              key={ep.episode_id}
                              onClick={() => jumpToFrameNumber(ep.start_frame, true)}
                              className="flex w-full items-center justify-between gap-2 px-2.5 py-2 text-left text-[11px] hover:bg-white/[0.025]"
                            >
                              <span className="text-zinc-300">{ep.summary}</span>
                              <span className={`shrink-0 rounded border px-1.5 py-0.5 text-[9.5px] uppercase ${SEV_BADGE[ep.highest_severity]}`}>
                                {ep.highest_severity === 'none' ? 'ok' : ep.highest_severity}
                              </span>
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* TAB: ASK AI */}
                  {tab === 'qa' && (
                    <div className="space-y-2.5 p-2.5">
                      <p className="text-[11px] text-zinc-400">
                        Ask follow-up questions grounded strictly in indexed patrol frames, with clickable citations.
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {[
                          'What objects were detected in this patrol?',
                          'Did any vehicle appear more than once?',
                          'What happened after midnight?',
                          'Is the drone battery healthy?',
                          'Summarize the most critical security alerts',
                        ].map((s) => (
                          <button
                            key={s}
                            onClick={() => submitQA(s)}
                            className="rounded border border-zinc-800 bg-[#0d0d0f] px-2.5 py-1 text-[10.5px] text-zinc-300 transition hover:border-orange-500/50 hover:text-zinc-100"
                          >
                            {s}
                          </button>
                        ))}
                      </div>

                      <form
                        onSubmit={(e) => {
                          e.preventDefault()
                          submitQA()
                        }}
                        className="flex gap-1.5"
                      >
                        <input
                          id="qa-input"
                          name="qa_input"
                          aria-label="Ask a follow-up question about this patrol"
                          value={qaInput}
                          onChange={(e) => setQaInput(e.target.value)}
                          placeholder="Type your own question..."
                          className="w-full rounded border border-zinc-800 bg-[#0d0d0f] px-2.5 py-1.5 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-orange-500/60 focus:outline-none"
                        />
                        <button
                          type="submit"
                          disabled={qaLoading}
                          className="inline-flex items-center gap-1 rounded bg-orange-500 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-orange-400 disabled:opacity-50"
                        >
                          <Send className="h-3 w-3" /> Ask
                        </button>
                      </form>

                      <div className="space-y-2">
                        {qaHistory.map((item, i) => (
                          <div key={i} className="space-y-1.5 rounded border border-zinc-800 bg-[#0d0d0f] p-2.5 text-xs">
                            <div className="font-medium text-orange-400">Q: {item.question}</div>
                            <p className="leading-relaxed text-zinc-200">{item.answer}</p>
                            {item.citations.length > 0 && (
                              <div className="flex flex-wrap gap-1 pt-0.5">
                                {item.citations.map((c) => (
                                  <button
                                    key={`${c.frame_number}-${c.timestamp}`}
                                    onClick={() => jumpToFrameNumber(c.frame_number, true)}
                                    className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 font-mono text-[9.5px] text-zinc-300 hover:border-orange-500/50 hover:text-white"
                                  >
                                    Jump to #{c.frame_number} ({c.timestamp.slice(0, 5)} · {c.zone_label})
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* TAB: TEST LIVE FRAME */}
                  {tab === 'inject' && (
                    <form onSubmit={handleInject} className="space-y-3 p-3 text-xs">
                      <p className="text-zinc-400">
                        Simulate an incoming camera frame and telemetry reading to verify live rule evaluation and cross-frame entity memory.
                      </p>

                      <div>
                        <div className="mb-1.5 text-[10.5px] font-medium text-zinc-400">Quick presets:</div>
                        <div className="flex flex-wrap gap-1.5">
                          <button
                            type="button"
                            onClick={() => applyPreset('truck')}
                            className="rounded border border-zinc-800 bg-[#0d0d0f] px-2 py-1 text-[10.5px] text-zinc-300 hover:border-orange-500/50 hover:text-zinc-100"
                          >
                            Repeat Blue Ford F150
                          </button>
                          <button
                            type="button"
                            onClick={() => applyPreset('intruder')}
                            className="rounded border border-zinc-800 bg-[#0d0d0f] px-2 py-1 text-[10.5px] text-zinc-300 hover:border-orange-500/50 hover:text-zinc-100"
                          >
                            Midnight Intruder
                          </button>
                          <button
                            type="button"
                            onClick={() => applyPreset('battery')}
                            className="rounded border border-zinc-800 bg-[#0d0d0f] px-2 py-1 text-[10.5px] text-zinc-300 hover:border-orange-500/50 hover:text-zinc-100"
                          >
                            Low Battery (14%)
                          </button>
                        </div>
                      </div>

                      <div>
                        <label htmlFor="inj-desc" className="mb-1 block font-medium text-zinc-300">
                          Simulated frame description
                        </label>
                        <textarea
                          id="inj-desc"
                          name="inj_desc"
                          rows={3}
                          value={injDesc}
                          onChange={(e) => setInjDesc(e.target.value)}
                          className="w-full rounded border border-zinc-800 bg-[#0d0d0f] p-2 text-zinc-100 focus:border-orange-500/60 focus:outline-none"
                        />
                      </div>

                      <div className="grid grid-cols-3 gap-2">
                        <div>
                          <label htmlFor="inj-zone" className="mb-1 block font-medium text-zinc-300">
                            Zone
                          </label>
                          <select
                            id="inj-zone"
                            name="inj_zone"
                            value={injZone}
                            onChange={(e) => setInjZone(e.target.value)}
                            className="w-full rounded border border-zinc-800 bg-[#0d0d0f] px-2 py-1.5 text-zinc-100"
                          >
                            {ZONE_OPTIONS.map((z) => (
                              <option key={z.id} value={z.id}>{z.label}</option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label htmlFor="inj-time" className="mb-1 block font-medium text-zinc-300">
                            Time (HH:MM:SS)
                          </label>
                          <input
                            id="inj-time"
                            name="inj_time"
                            value={injTime}
                            onChange={(e) => setInjTime(e.target.value)}
                            placeholder="18:15:00"
                            className="w-full rounded border border-zinc-800 bg-[#0d0d0f] px-2 py-1.5 font-mono text-zinc-100"
                          />
                        </div>
                        <div>
                          <label htmlFor="inj-battery" className="mb-1 block font-medium text-zinc-300">
                            Battery %
                          </label>
                          <input
                            id="inj-battery"
                            name="inj_battery"
                            type="number"
                            min={1}
                            max={100}
                            value={injBattery}
                            onChange={(e) => setInjBattery(Number(e.target.value))}
                            className="w-full rounded border border-zinc-800 bg-[#0d0d0f] px-2 py-1.5 font-mono text-zinc-100"
                          />
                        </div>
                      </div>

                      <button
                        type="submit"
                        disabled={injecting}
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-orange-500 px-3 py-2 font-semibold text-zinc-950 hover:bg-orange-400 disabled:opacity-50"
                      >
                        <PlusCircle className="h-3.5 w-3.5" />
                        {injecting ? 'Analyzing...' : 'Inject Frame & Run Agent'}
                      </button>
                    </form>
                  )}
                </div>
              </div>
            </div>
          )
        )}
      </main>
    </div>
  )
}
