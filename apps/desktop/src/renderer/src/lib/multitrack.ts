// Plays the stems of one song in sync, each with its own volume. Web Audio buffers start on the
// same audio-clock instant, so the stems never drift apart (separate <audio> elements could).
// A 4-minute stereo stem is ~85 MB decoded: load only what is about to play and dispose() after.

export type Track = { name: string; url: string; volume: number }

let shared: AudioContext | null = null
export function audioContext(): AudioContext {
  shared ??= new AudioContext({ latencyHint: 'playback' })
  return shared
}

/** Volume changes glide over ~20 ms so moving a fader never clicks. */
const VOLUME_GLIDE_S = 0.02
const START_DELAY_S = 0.05

export class MultiTrack {
  private readonly ctx = audioContext()
  private readonly master: GainNode
  private readonly gains = new Map<string, GainNode>()
  private readonly meters = new Map<string, { node: AnalyserNode; data: Float32Array<ArrayBuffer> }>()
  private readonly buffers = new Map<string, AudioBuffer>()
  private readonly abort = new AbortController()
  private sources: AudioBufferSourceNode[] = []
  private startedAt = 0 // audio-clock time of position 0 while playing
  private offset = 0 // position while not playing
  private wantPlay = false
  private disposed = false
  private _loaded = false
  private _playing = false
  readonly ready: Promise<void>
  onEnded: (() => void) | null = null
  onError: (() => void) | null = null
  onStateChange: (() => void) | null = null

  constructor(tracks: Track[]) {
    this.master = this.ctx.createGain()
    this.master.connect(this.ctx.destination)
    for (const t of tracks) {
      const g = this.ctx.createGain()
      g.gain.value = t.volume
      g.connect(this.master)
      this.gains.set(t.name, g)
      // Post-fader level for the strip's meter (a tap: analysers pass nothing on).
      const node = this.ctx.createAnalyser()
      node.fftSize = 1024
      g.connect(node)
      this.meters.set(t.name, { node, data: new Float32Array(node.fftSize) })
    }
    this.ready = this.load(tracks)
  }

  private async load(tracks: Track[]): Promise<void> {
    try {
      await Promise.all(
        tracks.map(async (t) => {
          const res = await fetch(t.url, { signal: this.abort.signal })
          if (!res.ok) throw new Error(`audio ${t.name}: HTTP ${res.status}`)
          const buffer = await this.ctx.decodeAudioData(await res.arrayBuffer())
          if (!this.disposed) this.buffers.set(t.name, buffer)
        })
      )
      if (this.disposed) return
      this._loaded = true
      this.onStateChange?.()
      if (this.wantPlay) this.play()
    } catch {
      if (!this.disposed) this.onError?.()
    }
  }

  get loaded(): boolean {
    return this._loaded
  }

  /** Playing, or asked to play and waiting for the audio to load. */
  get playing(): boolean {
    return this._playing || this.wantPlay
  }

  get duration(): number {
    let d = 0
    for (const b of this.buffers.values()) d = Math.max(d, b.duration)
    return d
  }

  get currentTime(): number {
    if (!this._playing) return this.offset
    return Math.min(this.duration, Math.max(0, this.ctx.currentTime - this.startedAt))
  }

  play(): void {
    if (this.disposed || this._playing) return
    if (!this._loaded) {
      this.wantPlay = true
      this.onStateChange?.()
      return
    }
    this.wantPlay = false
    if (this.offset >= this.duration) this.offset = 0
    void this.ctx.resume()
    const at = this.ctx.currentTime + START_DELAY_S
    this.startedAt = at - this.offset
    let longest: AudioBufferSourceNode | null = null
    for (const [name, buffer] of this.buffers) {
      const src = this.ctx.createBufferSource()
      src.buffer = buffer
      src.connect(this.gains.get(name)!)
      src.start(at, Math.min(this.offset, buffer.duration))
      this.sources.push(src)
      if (!longest || buffer.duration > (longest.buffer?.duration ?? 0)) longest = src
    }
    longest?.addEventListener('ended', () => {
      if (!this.sources.includes(longest!)) return // stopped on purpose
      this.sources = []
      this._playing = false
      this.offset = this.duration
      this.onStateChange?.()
      this.onEnded?.()
    })
    this._playing = true
    this.onStateChange?.()
  }

  pause(): void {
    this.wantPlay = false
    if (this._playing) {
      this.offset = this.currentTime
      this.stopSources()
      this._playing = false
    }
    this.onStateChange?.()
  }

  seek(seconds: number): void {
    const resume = this._playing
    if (resume) {
      this.stopSources()
      this._playing = false
    }
    this.offset = Math.max(0, Math.min(seconds, this.duration || seconds))
    if (resume) this.play()
    else this.onStateChange?.()
  }

  rewind(): void {
    this.seek(0)
  }

  setVolume(name: string, volume: number): void {
    const g = this.gains.get(name)
    if (g) g.gain.setTargetAtTime(volume, this.ctx.currentTime, VOLUME_GLIDE_S / 3)
  }

  /** Peak level of a track right now, after its volume (0 = silence, 1 = full scale). */
  level(name: string): number {
    const m = this.meters.get(name)
    if (!m || !this._playing) return 0
    m.node.getFloatTimeDomainData(m.data)
    let peak = 0
    for (const v of m.data) peak = Math.max(peak, Math.abs(v))
    return peak
  }

  private stopSources(): void {
    const running = this.sources
    this.sources = []
    for (const s of running) {
      try {
        s.stop()
      } catch {
        // not started yet
      }
      s.disconnect()
    }
  }

  /** Stop and release the decoded audio (the next song may need the memory). */
  dispose(): void {
    this.disposed = true
    this.wantPlay = false
    this.abort.abort()
    this.stopSources()
    this._playing = false
    for (const g of this.gains.values()) g.disconnect()
    for (const m of this.meters.values()) m.node.disconnect()
    this.master.disconnect()
    this.buffers.clear()
  }
}
