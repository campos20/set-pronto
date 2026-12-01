import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { apiGet, type Stem } from '../api/client'
import { useConnection } from '../api/hooks'

type Peaks = { peaks_per_second: number; duration_s: number; data: number[] }

type Props = {
  songId: string
  stem: Stem
  /** 0..1 position of the playhead, or null to hide it. */
  position: number | null
  onSeek?: (fraction: number) => void
  height?: number
  label: string
}

function cssVar(el: Element, name: string): string {
  return getComputedStyle(el).getPropertyValue(name).trim()
}

/** Min/max peaks drawn on a canvas; the played part is highlighted. */
export function Waveform({ songId, stem, position, onSeek, height = 96, label }: Props) {
  const conn = useConnection()
  const canvas = useRef<HTMLCanvasElement>(null)
  const peaks = useQuery({
    queryKey: ['peaks', songId, stem],
    queryFn: () => apiGet<Peaks>(conn, `/songs/${songId}/peaks?stem=${stem}`),
    staleTime: Infinity
  })

  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const draw = () => {
      const dpr = window.devicePixelRatio || 1
      const width = el.clientWidth
      el.width = Math.round(width * dpr)
      el.height = Math.round(height * dpr)
      const ctx = el.getContext('2d')
      if (!ctx) return
      ctx.scale(dpr, dpr)
      ctx.clearRect(0, 0, width, height)
      const data = peaks.data?.data
      if (!data || data.length === 0) return
      const buckets = data.length / 2
      const mid = height / 2
      const played = position == null ? -1 : position * width
      const base = cssVar(el, '--wave')
      const done = cssVar(el, '--wave-played')
      for (let x = 0; x < width; x++) {
        const from = Math.floor((x / width) * buckets)
        const to = Math.max(from + 1, Math.floor(((x + 1) / width) * buckets))
        let lo = 0
        let hi = 0
        for (let b = from; b < to; b++) {
          lo = Math.min(lo, data[2 * b])
          hi = Math.max(hi, data[2 * b + 1])
        }
        ctx.fillStyle = x <= played ? done : base
        ctx.fillRect(x, mid - hi * mid, 1, Math.max(1, (hi - lo) * mid))
      }
      if (played >= 0) {
        ctx.fillStyle = cssVar(el, '--text')
        ctx.fillRect(Math.min(played, width - 2), 0, 2, height)
      }
    }
    draw()
    const observer = new ResizeObserver(draw)
    observer.observe(el)
    return () => observer.disconnect()
  }, [peaks.data, position, height])

  return (
    <canvas
      ref={canvas}
      className="waveform"
      style={{ height }}
      role={onSeek ? 'slider' : 'img'}
      aria-label={label}
      aria-valuenow={position == null ? undefined : Math.round(position * 100)}
      onClick={(e) => {
        if (!onSeek) return
        const rect = e.currentTarget.getBoundingClientRect()
        onSeek((e.clientX - rect.left) / rect.width)
      }}
    />
  )
}
