// Plays the original song in practice mode, at any of its rendered keys and speeds, repeating a part
// without gaps. Positions are source seconds: swapping the audio for a slower one keeps the place.

import { audioContext } from '../../lib/multitrack'
import { inside, loopSamples, planFrom, positionAt, type Loop, type Plan } from './loop'

/** A piece of the song at one key and speed. `key` names the settings; `start` is where it begins. */
export type Clip = { key: string; tempo: number; start: number; buffer: AudioBuffer }

const START_DELAY_S = 0.03
const RAMP_S = 0.005
const LOOP_FADE_S = 0.01

type Running = { plan: Plan; clip: Clip; startedAt: number; gain: GainNode; sources: AudioBufferSourceNode[] }

function clipEnd(c: Clip): number {
  return c.start + c.buffer.duration * c.tempo
}

export class PracticeEngine {
  private readonly ctx = audioContext()
  private readonly master = this.ctx.createGain()
  private full: Clip | null = null // the whole song, possibly still at the previous settings
  private excerpt: Clip | null = null // just the loop, at the new settings (ready much sooner)
  private wanted = ''
  private loop: Loop | null = null
  private offset = 0
  private running: Running | null = null
  private looped: { clip: Clip; loop: Loop; buffer: AudioBuffer } | null = null
  private disposed = false
  onEnded: (() => void) | null = null

  constructor(private readonly duration: number) {
    this.master.connect(this.ctx.destination)
  }

  async decode(url: string, signal: AbortSignal): Promise<AudioBuffer> {
    const res = await fetch(url, { signal })
    if (!res.ok) throw new Error(`audio: HTTP ${res.status}`)
    const buffer = await this.ctx.decodeAudioData(await res.arrayBuffer())
    signal.throwIfAborted()
    return buffer
  }

  get playing(): boolean {
    return this.running !== null
  }

  /** The settings being heard (or that Play would use). */
  get heard(): string | null {
    return (this.running?.clip ?? this.pick(this.offset))?.key ?? null
  }

  get position(): number {
    const r = this.running
    if (!r) return this.offset
    return positionAt(r.plan, (this.ctx.currentTime - r.startedAt) * r.clip.tempo, this.duration)
  }

  /** Where "back to the start" goes: the loop's start while repeating. */
  get home(): number {
    return this.loop?.start ?? 0
  }

  setWanted(key: string): void {
    this.wanted = key
    this.refresh()
  }

  setFull(clip: Clip): void {
    this.full = clip
    if (this.excerpt?.key === clip.key && this.running?.clip !== this.excerpt) this.excerpt = null
    this.refresh()
  }

  setExcerpt(clip: Clip): void {
    this.excerpt = clip
    this.refresh()
  }

  /** The part to repeat (null: none). A cursor outside a new loop goes to its start. */
  setLoop(loop: Loop | null): void {
    const at = this.position
    this.loop = loop
    this.seek(loop && !inside(loop, at) ? loop.start : at)
  }

  seek(t: number): void {
    const resume = this.playing
    this.halt()
    this.offset = Math.max(0, Math.min(t, this.duration))
    if (resume) this.play()
  }

  play(): void {
    if (this.running || this.disposed) return
    if (this.offset >= this.duration - 0.05) this.offset = this.home
    const clip = this.pick(this.offset)
    if (!clip) return
    void this.ctx.resume()
    const plan = planFrom(this.offset, this.loop)
    const gain = this.ctx.createGain()
    gain.connect(this.master)
    const at = this.ctx.currentTime + START_DELAY_S
    gain.gain.setValueAtTime(0, at)
    gain.gain.linearRampToValueAtTime(1, at + RAMP_S)
    const sources: AudioBufferSourceNode[] = []
    const start = (buffer: AudioBuffer, when: number, from: number, length?: number) => {
      const src = this.ctx.createBufferSource()
      src.buffer = buffer
      src.connect(gain)
      src.start(when, Math.max(0, from), length)
      sources.push(src)
      return src
    }
    const inClip = (t: number) => (t - clip.start) / clip.tempo
    if (plan.loop) {
      const lead = Math.max(0, (plan.loop.start - plan.from) / clip.tempo)
      // The lead-in stops on the sample where the loop's buffer starts.
      if (lead > 0) start(clip.buffer, at, inClip(plan.from), lead)
      const src = start(this.loopBuffer(clip, plan.loop), at + lead, Math.max(0, (plan.from - plan.loop.start) / clip.tempo))
      src.loop = true
    } else {
      const src = start(clip.buffer, at, inClip(plan.from))
      src.addEventListener('ended', () => {
        if (this.running?.sources[0] !== src) return // stopped on purpose
        this.running = null
        this.offset = this.home
        this.onEnded?.()
      })
    }
    this.running = { plan, clip, startedAt: at, gain, sources }
  }

  pause(): void {
    const at = this.position
    this.halt()
    this.offset = at
  }

  setVolume(volume: number): void {
    this.master.gain.setTargetAtTime(volume, this.ctx.currentTime, 0.01)
  }

  dispose(): void {
    this.disposed = true
    this.halt()
    // Let the last fade-out finish before cutting the output.
    window.setTimeout(() => this.master.disconnect(), 100)
    this.full = this.excerpt = this.looped = null
  }

  /** Audio for playing from `t`: the wanted settings if we have them there, else whatever is loaded. */
  private pick(t: number): Clip | null {
    if (this.full?.key === this.wanted) return this.full
    const e = this.excerpt
    const covers = e && this.loop && inside(this.loop, t) && e.start <= this.loop.start && clipEnd(e) >= this.loop.end - 0.01
    return covers && e.key === this.wanted ? e : this.full
  }

  /** New audio arrived (or other settings are wanted): swap to it without losing the place. */
  private refresh(): void {
    const r = this.running
    if (!r || r.clip.key === this.wanted) return
    const at = this.position
    if (this.pick(at) !== r.clip) this.seek(at)
  }

  private loopBuffer(clip: Clip, loop: Loop): AudioBuffer {
    const c = this.looped
    if (c && c.clip === clip && c.loop.start === loop.start && c.loop.end === loop.end) return c.buffer
    const rate = clip.buffer.sampleRate
    const frame = (t: number) => Math.max(0, Math.min(clip.buffer.length, Math.round(((t - clip.start) / clip.tempo) * rate)))
    const a = frame(loop.start)
    const b = Math.max(a + 1, frame(loop.end))
    const buffer = this.ctx.createBuffer(clip.buffer.numberOfChannels, b - a, rate)
    for (let ch = 0; ch < buffer.numberOfChannels; ch++) {
      buffer.copyToChannel(loopSamples(clip.buffer.getChannelData(ch), a, b, Math.round(LOOP_FADE_S * rate)), ch)
    }
    this.looped = { clip, loop, buffer }
    return buffer
  }

  private halt(): void {
    const r = this.running
    this.running = null
    if (!r) return
    const now = this.ctx.currentTime
    r.gain.gain.cancelScheduledValues(now)
    r.gain.gain.setTargetAtTime(0, now, RAMP_S / 2)
    for (const s of r.sources) s.stop(now + 4 * RAMP_S)
  }
}
