// What the live player plays a song with: one streamed file (<audio>), or for stems-mode songs
// every stem in sync (Web Audio) so the show mixer can change each stem's volume.

import { MultiTrack, type Track } from '../../lib/multitrack'

export interface Deck {
  play(): void
  pause(): void
  rewind(): void
  setVolume(stem: string, volume: number): void
  /** Peak level of a stem right now (0 when not playing or not a stems deck). */
  level(stem: string): number
  readonly currentTime: number
  readonly duration: number
  dispose(): void
  onEnded: (() => void) | null
  onError: (() => void) | null
}

export class MediaDeck implements Deck {
  private readonly el: HTMLAudioElement
  onEnded: (() => void) | null = null
  onError: (() => void) | null = null

  constructor(url: string) {
    this.el = new Audio()
    this.el.preload = 'auto'
    this.el.src = url
    this.el.addEventListener('ended', () => this.onEnded?.())
    this.el.addEventListener('error', () => this.onError?.())
  }

  play(): void {
    void this.el.play().catch(() => this.onError?.())
  }
  pause(): void {
    this.el.pause()
  }
  rewind(): void {
    this.el.currentTime = 0
  }
  setVolume(): void {
    // a single mixed file: nothing to mix
  }
  level(): number {
    return 0
  }
  get currentTime(): number {
    return this.el.currentTime
  }
  get duration(): number {
    return Number.isFinite(this.el.duration) ? this.el.duration : 0
  }
  dispose(): void {
    this.el.pause()
    this.el.removeAttribute('src')
    this.el.load() // releases the buffered audio
  }
}

export class StemDeck implements Deck {
  private readonly mt: MultiTrack
  constructor(tracks: Track[]) {
    this.mt = new MultiTrack(tracks)
    this.mt.onEnded = () => this.onEnded?.()
    this.mt.onError = () => this.onError?.()
  }
  onEnded: (() => void) | null = null
  onError: (() => void) | null = null
  play(): void {
    this.mt.play()
  }
  pause(): void {
    this.mt.pause()
  }
  rewind(): void {
    this.mt.rewind()
  }
  setVolume(stem: string, volume: number): void {
    this.mt.setVolume(stem, volume)
  }
  level(stem: string): number {
    return this.mt.level(stem)
  }
  get currentTime(): number {
    return this.mt.currentTime
  }
  get duration(): number {
    return this.mt.duration
  }
  dispose(): void {
    this.mt.dispose()
  }
}
