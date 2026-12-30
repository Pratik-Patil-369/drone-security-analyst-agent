# DESIGN.md — Tactical Operations Console System

Inspired by **Anduril Lattice**, **FlytBase Cockpit**, and **Linear/Vercel** engineering density.

## Strict Anti-Slop Rules
- **NO purple/indigo gradients**, no decorative glowing blobs, no oversized `rounded-2xl` cards.
- **Matte charcoal surfaces:** `#09090b` (canvas) → `#0d0d0f` (inset/header panels) → `#111113` (cards), separated by crisp `1px` borders (`#27272a` / `zinc-800`).
- **Safety-orange & operational severity semantics:**
  - `#f97316` (Safety Orange) — active drone marker, flight path, primary CTA, threshold line
  - `#22c55e` / `#10b981` (Emerald) — healthy/clear, skipped quiet frames, token savings
  - `#3b82f6` (Blue) — medium alerts (repeat vehicle entry, low battery/link warning)
  - `#f59e0b` (Amber) — high alerts, after-hours caution
  - `#ef4444` (Red) — critical perimeter breach, escalated loitering alert
- **Typography:** `Inter` for plain-English UI copy; **`JetBrains Mono`** (`font-mono tabular-nums`) for every timestamp, GPS coordinate, altitude, battery %, surprise score, frame ID, and token/cost metric.
- **Responsive clarity:** Single-column stacked console below `1280px` (un-stuck header so wrapped rows never obscure the map, pinned scenario label with scroll fade); balanced 2-column split at `1280px+`.
