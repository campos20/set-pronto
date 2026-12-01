// Web Audio playback of the edit list over the pitch/tempo-adjusted audio: only kept segments
// play, with their fades and short anti-click ramps at cuts. Times are timeline seconds.

import { playbackPieces, type Seg } from './editlist'

const JOIN = 0.01

type Running = { sources: AudioBufferSourceNode[]; ctxStart: number; plan: { start: number; end: number; at: number }[] }

export class EditorEngine {
  private ctx: AudioContext
  private buffer: AudioBuffer | null = null
  private running: Running | null = null
  private endTimer: number | null = null
  onEnded: (() => void) | null = null

  constructor() {
    this.ctx = new AudioContext({ latencyHint: 'playback' })
  }

  async load(url: string): Promise<number> {
    const res = await fetch(url)
    if (!res.ok) throw new Error(`audio: HTTP ${res.status}`)
    this.buffer = await this.ctx.decodeAudioData(await res.arrayBuffer())
    return this.buffer.duration
  }

  get duration(): number {
    return this.buffer?.duration ?? 0
  }

  get playing(): boolean {
    return this.running !== null
  }

  /** Play kept audio from timeline position `from`, up to `until` (e.g. a loop selection). */
  play(segs: Seg[], from: number, until = Infinity): void {
    this.stop()
    if (!this.buffer) return
    void this.ctx.resume()
    const startAt = this.ctx.currentTime + 0.05
    let at = 0
    const sources: AudioBufferSourceNode[] = []
    const plan: Running['plan'] = []
    for (const piece of playbackPieces(segs, from, Math.min(until, this.buffer.duration))) {
      const seg = segs[piece.seg]
      const len = piece.end - piece.start
      const src = this.ctx.createBufferSource()
      src.buffer = this.buffer
      const gain = this.ctx.createGain()
      src.connect(gain).connect(this.ctx.destination)
      const t0 = startAt + at
      // One gain curve per piece: segment fades (measured from the segment's own edges) and a short
      // ramp wherever playback jumps over a cut, so joins never click. A single automation event
      // per node avoids Web Audio's overlapping-event errors.
      const total = this.buffer.duration
      const rampIn = piece.start > 0 ? JOIN : 0
      const rampOut = piece.end < total - 1e-3 ? JOIN : 0
      const envelope = (t: number) => {
        const intoSeg = t - seg.start
        const toSegEnd = seg.end - t
        let v = 1
        if (seg.fadeIn > 0 && intoSeg < seg.fadeIn) v = Math.min(v, Math.sin(((intoSeg / seg.fadeIn) * Math.PI) / 2))
        if (seg.fadeOut > 0 && toSegEnd < seg.fadeOut) v = Math.min(v, Math.sin(((toSegEnd / seg.fadeOut) * Math.PI) / 2))
        if (rampIn && t - piece.start < rampIn) v = Math.min(v, (t - piece.start) / rampIn)
        if (rampOut && piece.end - t < rampOut) v = Math.min(v, (piece.end - t) / rampOut)
        return Math.max(0, Math.min(1, v))
      }
      const steps = Math.max(2, Math.ceil(len * 200)) // 5 ms resolution
      const curve = new Float32Array(steps)
      for (let k = 0; k < steps; k++) curve[k] = envelope(piece.start + (k / (steps - 1)) * len)
      gain.gain.setValueCurveAtTime(curve, t0, len)
      src.start(t0, piece.start, len)
      sources.push(src)
      plan.push({ start: piece.start, end: piece.end, at })
      at += len
    }
    if (!sources.length) return
    this.running = { sources, ctxStart: startAt, plan }
    this.endTimer = window.setTimeout(() => {
      this.running = null
      this.onEnded?.()
    }, (at + 0.1) * 1000)
  }

  /** Current timeline position while playing (null when stopped). */
  position(): number | null {
    const r = this.running
    if (!r) return null
    const e = Math.max(0, this.ctx.currentTime - r.ctxStart)
    for (const p of r.plan) {
      if (e <= p.at + (p.end - p.start)) return p.start + Math.max(0, e - p.at)
    }
    return r.plan[r.plan.length - 1].end
  }

  stop(): void {
    if (this.endTimer !== null) window.clearTimeout(this.endTimer)
    this.endTimer = null
    for (const s of this.running?.sources ?? []) {
      try {
        s.stop()
      } catch {
        // already stopped
      }
    }
    this.running = null
  }

  dispose(): void {
    this.stop()
    void this.ctx.close()
  }
}
