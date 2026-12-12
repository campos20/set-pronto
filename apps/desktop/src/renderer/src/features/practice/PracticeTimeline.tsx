import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { css, rulerLabel, rulerStep, wheelView, type Peaks, type View } from '../editor/Timeline'
import { makeLoop, type Loop } from './loop'

type Props = {
  duration: number
  peaks: Peaks | null
  loop: Loop | null
  loopOn: boolean
  /** Start marked with A, waiting for B. */
  pending: number | null
  playhead: number
  grid: number[] // beats (source seconds)
  view: View
  onView: (v: View) => void
  snapTime: (t: number) => number
  onSeek: (t: number) => void
  onLoop: (loop: Loop) => void
  onWidth: (width: number) => void
}

const RULER = 24
const CYCLE = 14 // the loop's bar, under the ruler like a DAW's cycle area
const TOP = RULER + CYCLE
const EDGE_PX = 6
const BEATS_PER_BAR = 4

type Drag = { anchor: number; x0: number; moved: boolean }

/** The song's waveform with its beats: click to place the cursor, drag to choose the part to repeat. */
export function PracticeTimeline(props: Props) {
  const { t } = useTranslation()
  const { duration, peaks, loop, loopOn, pending, playhead, grid, view } = props
  const canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ width: 800, height: 240 })
  const [draft, setDraft] = useState<Loop | null>(null)
  const [overEdge, setOverEdge] = useState(false)
  const drag = useRef<Drag | null>(null)
  const { width, height } = size
  const onWidth = useRef(props.onWidth)
  onWidth.current = props.onWidth

  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const ro = new ResizeObserver(() => {
      if (!el.clientWidth) return
      setSize({ width: el.clientWidth, height: el.clientHeight })
      onWidth.current(el.clientWidth)
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  useEffect(() => {
    const el = canvas.current
    const ctx = el?.getContext('2d')
    if (!el || !ctx) return
    const dpr = window.devicePixelRatio || 1
    el.width = Math.round(width * dpr)
    el.height = Math.round(height * dpr)
    ctx.scale(dpr, dpr)
    const x = (time: number) => (time - view.start) * view.pxPerSec
    const h = height - TOP
    const mid = TOP + h / 2
    const shown = draft ?? loop
    const active = draft !== null || loopOn

    ctx.fillStyle = css(el, '--track')
    ctx.fillRect(0, 0, width, height)
    ctx.fillStyle = css(el, '--surface-2')
    ctx.fillRect(0, 0, width, TOP)

    const step = rulerStep(view.pxPerSec)
    ctx.fillStyle = css(el, '--muted')
    ctx.font = '11px system-ui, sans-serif'
    for (let s = Math.floor(view.start / step) * step; x(s) < width; s += step) {
      ctx.fillRect(x(s), RULER - 8, 1, 8)
      ctx.fillText(rulerLabel(s, step), x(s) + 4, 14)
    }

    // Beats, leaving out the weak ones when they would be too close together.
    const beatPx = grid.length > 1 ? ((grid[grid.length - 1] - grid[0]) / (grid.length - 1)) * view.pxPerSec : 0
    const weak = css(el, '--grid')
    const strong = css(el, '--grid-strong')
    grid.forEach((g, i) => {
      const bar = i % BEATS_PER_BAR === 0
      const gx = x(g)
      if (gx < 0 || gx > width || (bar ? beatPx * BEATS_PER_BAR : beatPx) < 6) return
      ctx.fillStyle = bar ? strong : weak
      ctx.fillRect(gx, TOP, 1, h)
    })

    if (shown) {
      const a = x(shown.start)
      const b = x(shown.end)
      ctx.fillStyle = css(el, active ? '--loop-soft' : '--grid')
      ctx.fillRect(a, TOP, b - a, h)
      ctx.fillStyle = css(el, active ? '--loop' : '--wave')
      ctx.fillRect(a, RULER, b - a, CYCLE)
      ctx.fillRect(a - 1, RULER, 2, height - RULER)
      ctx.fillRect(b - 1, RULER, 2, height - RULER)
    }

    if (peaks) {
      const { data, peaks_per_second: pps } = peaks
      const on = css(el, '--wave-played')
      const off = css(el, '--wave')
      ctx.fillStyle = on
      let last = on
      for (let px = 0; px < width; px++) {
        const t0 = view.start + px / view.pxPerSec
        const t1 = t0 + 1 / view.pxPerSec
        if (t0 > duration) break
        const b0 = Math.floor(t0 * pps)
        const b1 = Math.min(data.length / 2, Math.max(b0 + 1, Math.ceil(t1 * pps)))
        let lo = 0
        let hi = 0
        for (let b = b0; b < b1; b++) {
          lo = Math.min(lo, data[2 * b])
          hi = Math.max(hi, data[2 * b + 1])
        }
        // While repeating, only the loop is in color.
        const color = !active || !shown || (t0 >= shown.start && t0 < shown.end) ? on : off
        if (color !== last) ctx.fillStyle = last = color
        ctx.fillRect(px, mid - hi * (h / 2 - 6), 1, Math.max(1, (hi - lo) * (h / 2 - 6)))
      }
    }

    if (pending !== null) {
      ctx.fillStyle = css(el, '--loop')
      ctx.fillRect(x(pending) - 1, RULER, 2, height - RULER)
      ctx.font = 'bold 11px system-ui, sans-serif'
      ctx.fillText('A', x(pending) + 4, RULER + 11)
    }

    ctx.fillStyle = css(el, '--text')
    const px = Math.round(x(playhead))
    ctx.fillRect(px - 1, 0, 2, height)
    ctx.beginPath()
    ctx.moveTo(px - 6, 0)
    ctx.lineTo(px + 6, 0)
    ctx.lineTo(px, 8)
    ctx.fill()
  }, [width, height, duration, peaks, loop, loopOn, pending, draft, playhead, grid, view])

  const pointer = (e: React.MouseEvent) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left
    return { px, time: Math.max(0, Math.min(duration, view.start + px / view.pxPerSec)) }
  }
  /** The opposite end of the loop when the pointer is on one of its edges. */
  const edgeAnchor = (px: number): number | null => {
    if (!loop) return null
    const near = (time: number) => Math.abs(px - (time - view.start) * view.pxPerSec) <= EDGE_PX
    return near(loop.end) ? loop.start : near(loop.start) ? loop.end : null
  }

  return (
    <canvas
      ref={canvas}
      className={`practice-canvas${overEdge ? ' over-edge' : ''}`}
      role="img"
      aria-label={t('practice.timeline_label')}
      onPointerDown={(e) => {
        if (e.button !== 0) return
        const { px, time } = pointer(e)
        e.currentTarget.setPointerCapture(e.pointerId)
        drag.current = { anchor: edgeAnchor(px) ?? props.snapTime(time), x0: px, moved: false }
      }}
      onPointerMove={(e) => {
        const { px, time } = pointer(e)
        const d = drag.current
        if (!d) {
          setOverEdge(edgeAnchor(px) !== null)
          return
        }
        if (!d.moved && Math.abs(px - d.x0) <= 3) return
        d.moved = true
        setDraft(makeLoop(d.anchor, props.snapTime(time), duration))
      }}
      onPointerUp={(e) => {
        const d = drag.current
        drag.current = null
        setDraft(null)
        if (!d) return
        const { time } = pointer(e)
        if (!d.moved) {
          props.onSeek(time)
          return
        }
        const next = makeLoop(d.anchor, props.snapTime(time), duration)
        if (next) props.onLoop(next)
      }}
      onPointerCancel={() => {
        drag.current = null
        setDraft(null)
      }}
      onWheel={(e) => props.onView(wheelView(view, e, pointer(e).px, width, duration))}
    />
  )
}
