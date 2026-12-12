import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Seg } from './editlist'

export type View = { start: number; pxPerSec: number }
export type Peaks = { peaks_per_second: number; data: number[] }

type Props = {
  duration: number
  peaks: Peaks | null
  segs: Seg[]
  selection: [number, number] | null
  playhead: number
  grid: number[] // snap/beat lines (timeline seconds)
  strongEvery: number // every Nth grid line is drawn stronger (bars)
  view: View
  onView: (v: View) => void
  snapTime: (t: number) => number
  onSeek: (t: number) => void
  onSelect: (range: [number, number] | null) => void
  onFade: (seg: number, which: 'in' | 'out', seconds: number, phase: 'move' | 'end') => void
  /** Reports the canvas' laid-out width (the editor fits/zooms with it). */
  onWidth?: (width: number) => void
}

const HEIGHT = 200
const RULER = 22
const HANDLE = 7
const MIN_PX_PER_SEC = 2
const MAX_PX_PER_SEC = 800

export function css(el: Element, name: string): string {
  return getComputedStyle(el).getPropertyValue(name).trim()
}

export function rulerStep(pxPerSec: number): number {
  for (const s of [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60]) if (s * pxPerSec >= 70) return s
  return 120
}

export function rulerLabel(t: number, step: number): string {
  const m = Math.floor(t / 60)
  const s = t - m * 60
  return step < 1 ? `${m}:${s.toFixed(1).padStart(4, '0')}` : `${m}:${String(Math.round(s)).padStart(2, '0')}`
}

type Drag =
  | { kind: 'select'; from: number; x0: number; moved: boolean }
  | { kind: 'fade'; seg: number; which: 'in' | 'out' }

export function Timeline(props: Props) {
  const { t } = useTranslation()
  const { duration, peaks, segs, selection, playhead, grid, strongEvery, view, onView } = props
  const canvas = useRef<HTMLCanvasElement>(null)
  const [width, setWidth] = useState(800)
  const drag = useRef<Drag | null>(null)

  const x = useCallback((time: number) => (time - view.start) * view.pxPerSec, [view])
  const timeAt = useCallback((px: number) => view.start + px / view.pxPerSec, [view])

  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const ro = new ResizeObserver(() => {
      setWidth(el.clientWidth)
      if (el.clientWidth > 0) props.onWidth?.(el.clientWidth)
    })
    ro.observe(el)
    return () => ro.disconnect()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // ---- drawing ----
  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const dpr = window.devicePixelRatio || 1
    el.width = Math.round(width * dpr)
    el.height = Math.round(HEIGHT * dpr)
    const ctx = el.getContext('2d')
    if (!ctx) return
    ctx.scale(dpr, dpr)
    const top = RULER
    const h = HEIGHT - RULER
    const mid = top + h / 2
    const kept = (time: number) => segs.some((s) => time >= s.start && time <= s.end)

    ctx.fillStyle = css(el, '--surface')
    ctx.fillRect(0, 0, width, HEIGHT)

    // ruler
    const step = rulerStep(view.pxPerSec)
    ctx.fillStyle = css(el, '--muted')
    ctx.font = '11px system-ui, sans-serif'
    for (let tt = Math.floor(view.start / step) * step; x(tt) < width; tt += step) {
      if (tt < 0) continue
      ctx.fillRect(x(tt), RULER - 6, 1, 6)
      ctx.fillText(rulerLabel(tt, step), x(tt) + 3, 12)
    }

    // grid (beats or time)
    grid.forEach((g, i) => {
      const gx = x(g)
      if (gx < 0 || gx > width) return
      ctx.fillStyle = i % strongEvery === 0 ? css(el, '--grid-strong') : css(el, '--grid')
      ctx.fillRect(gx, top, 1, h)
    })

    // removed regions
    ctx.fillStyle = css(el, '--removed')
    let cursor = 0
    for (const s of [...segs, { start: duration, end: duration, fadeIn: 0, fadeOut: 0 }]) {
      if (s.start > cursor) ctx.fillRect(x(cursor), top, x(s.start) - x(cursor), h)
      cursor = Math.max(cursor, s.end)
    }

    // waveform
    if (peaks) {
      const data = peaks.data
      const pps = peaks.peaks_per_second
      const on = css(el, '--wave-played')
      const off = css(el, '--wave')
      for (let px = 0; px < width; px++) {
        const t0 = timeAt(px)
        const t1 = timeAt(px + 1)
        if (t1 < 0 || t0 > duration) continue
        const b0 = Math.max(0, Math.floor(t0 * pps))
        const b1 = Math.min(data.length / 2, Math.max(b0 + 1, Math.ceil(t1 * pps)))
        let lo = 0
        let hi = 0
        for (let b = b0; b < b1; b++) {
          lo = Math.min(lo, data[2 * b])
          hi = Math.max(hi, data[2 * b + 1])
        }
        ctx.fillStyle = kept((t0 + t1) / 2) ? on : off
        ctx.fillRect(px, mid - hi * (h / 2), 1, Math.max(1, (hi - lo) * (h / 2)))
      }
    }

    // fades (gain line) and cut edges
    ctx.strokeStyle = css(el, '--text')
    ctx.lineWidth = 1.5
    segs.forEach((s) => {
      if (s.fadeIn > 0) {
        ctx.beginPath()
        ctx.moveTo(x(s.start), top + h)
        ctx.lineTo(x(s.start + s.fadeIn), top + 4)
        ctx.stroke()
      }
      if (s.fadeOut > 0) {
        ctx.beginPath()
        ctx.moveTo(x(s.end - s.fadeOut), top + 4)
        ctx.lineTo(x(s.end), top + h)
        ctx.stroke()
      }
      ctx.fillStyle = css(el, '--cut')
      if (s.start > 0) ctx.fillRect(x(s.start) - 1, top, 2, h)
      if (s.end < duration) ctx.fillRect(x(s.end) - 1, top, 2, h)
    })

    // selection
    if (selection) {
      const [a, b] = selection
      ctx.fillStyle = css(el, '--selection')
      ctx.fillRect(x(a), top, x(b) - x(a), h)
    }

    // fade handles
    ctx.fillStyle = css(el, '--accent')
    segs.forEach((s) => {
      for (const hx of [x(s.start + s.fadeIn), x(s.end - s.fadeOut)]) {
        ctx.fillRect(hx - HANDLE / 2, top + 1, HANDLE, HANDLE)
      }
    })

    // playhead
    ctx.fillStyle = css(el, '--text')
    ctx.fillRect(Math.round(x(playhead)) - 1, 0, 2, HEIGHT)
  }, [width, duration, peaks, segs, selection, playhead, grid, strongEvery, view, x, timeAt])

  // ---- interaction ----
  const local = (e: React.PointerEvent | React.WheelEvent) => {
    const rect = e.currentTarget.getBoundingClientRect()
    return { px: e.clientX - rect.left, py: e.clientY - rect.top }
  }

  const handleAt = (px: number, py: number): { seg: number; which: 'in' | 'out' } | null => {
    if (py < RULER || py > RULER + HANDLE + 8) return null
    for (let i = 0; i < segs.length; i++) {
      const s = segs[i]
      if (Math.abs(px - x(s.start + s.fadeIn)) <= HANDLE) return { seg: i, which: 'in' }
      if (Math.abs(px - x(s.end - s.fadeOut)) <= HANDLE) return { seg: i, which: 'out' }
    }
    return null
  }

  return (
    <canvas
      ref={canvas}
      className="timeline"
      style={{ height: HEIGHT }}
      role="application"
      aria-label={t('editor.timeline_label')}
      onPointerDown={(e) => {
        const { px, py } = local(e)
        e.currentTarget.setPointerCapture(e.pointerId)
        const handle = handleAt(px, py)
        drag.current = handle
          ? { kind: 'fade', ...handle }
          : { kind: 'select', from: props.snapTime(timeAt(px)), x0: px, moved: false }
      }}
      onPointerMove={(e) => {
        const d = drag.current
        if (!d) return
        const { px } = local(e)
        const time = Math.max(0, Math.min(duration, timeAt(px)))
        if (d.kind === 'fade') {
          const s = segs[d.seg]
          props.onFade(d.seg, d.which, d.which === 'in' ? time - s.start : s.end - time, 'move')
        } else if (Math.abs(px - d.x0) > 3) {
          d.moved = true
          const to = props.snapTime(time)
          props.onSelect([Math.min(d.from, to), Math.max(d.from, to)])
        }
      }}
      onPointerUp={(e) => {
        const d = drag.current
        drag.current = null
        if (!d) return
        if (d.kind === 'fade') {
          const s = segs[d.seg]
          const time = Math.max(0, Math.min(duration, timeAt(local(e).px)))
          props.onFade(d.seg, d.which, d.which === 'in' ? time - s.start : s.end - time, 'end')
        } else if (!d.moved) {
          props.onSelect(null)
          props.onSeek(Math.max(0, Math.min(duration, d.from)))
        }
      }}
      onWheel={(e) => onView(wheelView(view, e, local(e).px, width, duration))}
    />
  )
}

function clampView(v: View, width: number, duration: number): View {
  const pxPerSec = Math.min(MAX_PX_PER_SEC, Math.max(MIN_PX_PER_SEC, v.pxPerSec))
  const visible = width / pxPerSec
  const start = Math.max(0, Math.min(v.start, Math.max(0, duration - visible)))
  return { start, pxPerSec }
}

/** Scroll, or zoom around the pointer with Cmd/Ctrl (trackpad pinch). */
export function wheelView(view: View, e: React.WheelEvent, px: number, width: number, duration: number): View {
  if (e.ctrlKey || e.metaKey) {
    const anchor = view.start + px / view.pxPerSec
    const pxPerSec = view.pxPerSec * Math.exp(-e.deltaY * 0.002)
    return clampView({ pxPerSec, start: anchor - px / pxPerSec }, width, duration)
  }
  const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY
  return clampView({ ...view, start: view.start + delta / view.pxPerSec }, width, duration)
}

export function fitView(duration: number, width: number): View {
  return { start: 0, pxPerSec: Math.max(MIN_PX_PER_SEC, Math.min(MAX_PX_PER_SEC, width / Math.max(duration, 1))) }
}

export function zoomView(view: View, factor: number, width: number, duration: number, around: number): View {
  const pxPerSec = Math.min(MAX_PX_PER_SEC, Math.max(MIN_PX_PER_SEC, view.pxPerSec * factor))
  const visible = width / pxPerSec
  const start = Math.max(0, Math.min(around - visible / 2, Math.max(0, duration - visible)))
  return { start, pxPerSec }
}
