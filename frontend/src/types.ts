export type Severity = 'none' | 'low' | 'medium' | 'high' | 'critical'

export interface Telemetry {
  timestamp: string
  drone_id: string
  zone: string
  lat: number
  lon: number
  altitude_m: number
  heading_deg: number
  speed_mps: number
  battery_pct: number
  camera_pitch_deg: number
  link_quality_pct: number
}

export interface ExtractedEntity {
  entity_key: string
  entity_type: string
  label: string
  action: string
  visit_count: number
  dwell_seconds: number
}

export interface AlertRecord {
  id: string
  scenario_id: string
  frame_number: number
  timestamp: string
  zone: string
  severity: Exclude<Severity, 'none'>
  rule_id: string
  title: string
  message: string
  recommendation: string
  entity_keys: string[]
  episode_id: string | null
  deduplicated: boolean
  escalated_from?: Severity | null
  end_timestamp?: string | null
  end_frame_number?: number | null
}

export interface IndexedFrame {
  id: string
  scenario_id: string
  frame_number: number
  timestamp: string
  zone: string
  description: string
  enriched_caption: string
  objects: string[]
  entities: ExtractedEntity[]
  telemetry: Telemetry
  surprise_score: number
  llm_invoked: boolean
  episode_id: string | null
  severity: Severity
  log_line: string
  relevance_score?: number
}

export interface EventEpisode {
  episode_id: string
  scenario_id: string
  zone: string
  primary_label: string
  start_time: string
  end_time: string
  start_frame: number
  end_frame: number
  frame_count: number
  dwell_seconds: number
  highest_severity: Severity
  summary: string
}

export interface EntityMemoryItem {
  entity_key: string
  label: string
  entity_type: string
  visit_count: number
  first_seen: string
  last_seen: string
  last_zone: string
  dwell_seconds: number
  zones_visited: string[]
  timestamps: string[]
}

export interface CascadeMetrics {
  total_frames: number
  llm_frames_processed: number
  edge_skipped_frames: number
  estimated_naive_tokens: number
  estimated_cascade_tokens: number
  token_savings_pct: number
  naive_cost_per_drone_day_usd: number
  cascade_cost_per_drone_day_usd: number
  mode: 'gemini' | 'deterministic_fallback'
  baseline_comparison: {
    stateless_alerts_without_dedup: number
    episode_dedup_alerts: number
  }
}

export interface ScenarioMeta {
  id: string
  name: string
  subtitle: string
  badge: string
  expected_highlights: string[]
  frame_count: number
}

export interface ScenarioAnalysisResult {
  scenario: ScenarioMeta
  summary: string
  frames: IndexedFrame[]
  alerts: AlertRecord[]
  episodes: EventEpisode[]
  entity_memory: Record<string, EntityMemoryItem>
  metrics: CascadeMetrics
}

export interface QACitation {
  frame_number: number
  timestamp: string
  zone: string
  zone_label: string
  severity: Severity
  log_line: string
  relevance_score: number
}

export interface QAResponse {
  question: string
  answer: string
  mode: 'gemini' | 'deterministic_fallback'
  citations: QACitation[]
  suggested_followups: string[]
}
