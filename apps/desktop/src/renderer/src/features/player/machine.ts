// Live player state machine (pure, unit-tested). Audio elements follow this state; never the
// other way round, so every transition is explicit and testable.

export type Between = 'stop' | 'auto'
export type Phase = 'ready' | 'playing' | 'paused' | 'gap' | 'finished'

export type PlayerConfig = {
  /** Behaviour after each song (item override already resolved). */
  between: Between[]
  gapSeconds: number
}

export type PlayerState = {
  index: number
  phase: Phase
  /** For phase 'gap': when (ms, wall clock) the next song starts. */
  gapEndsAt: number | null
}

export type PlayerEvent =
  | { type: 'toggle' } // space / big button
  | { type: 'ended'; now: number } // current song finished
  | { type: 'gapDone' } // countdown reached zero
  | { type: 'skipGap' } // "play now" during the countdown
  | { type: 'holdGap' } // "wait" during the countdown: stay cued
  | { type: 'next' }
  | { type: 'prev' }
  | { type: 'jump'; index: number }

export const initialState: PlayerState = { index: 0, phase: 'ready', gapEndsAt: null }

/** Actions that interrupt music while it plays; the UI asks for confirmation first. */
export function needsConfirmation(state: PlayerState, event: PlayerEvent['type']): boolean {
  return state.phase === 'playing' && (event === 'next' || event === 'prev' || event === 'jump')
}

export function reduce(state: PlayerState, event: PlayerEvent, cfg: PlayerConfig): PlayerState {
  const count = cfg.between.length
  const last = count - 1
  const cue = (index: number): PlayerState => ({ index, phase: 'ready', gapEndsAt: null })
  const play = (index: number): PlayerState => ({ index, phase: 'playing', gapEndsAt: null })
  if (count === 0) return state

  switch (event.type) {
    case 'toggle':
      if (state.phase === 'playing') return { ...state, phase: 'paused' }
      if (state.phase === 'ready' || state.phase === 'paused') return { ...state, phase: 'playing' }
      if (state.phase === 'gap') return play(state.index + 1)
      if (state.phase === 'finished') return state // nothing to toggle; restarting must be explicit
      return state
    case 'ended':
      if (state.phase !== 'playing') return state
      if (state.index >= last) return { ...state, phase: 'finished', gapEndsAt: null }
      if (cfg.between[state.index] === 'auto') {
        return { ...state, phase: 'gap', gapEndsAt: event.now + cfg.gapSeconds * 1000 }
      }
      return cue(state.index + 1)
    case 'gapDone':
    case 'skipGap':
      return state.phase === 'gap' ? play(state.index + 1) : state
    case 'holdGap':
      return state.phase === 'gap' ? cue(state.index + 1) : state
    case 'next':
      if (state.phase === 'gap') return cue(state.index + 1)
      return state.index < last ? cue(state.index + 1) : state
    case 'prev':
      if (state.phase === 'gap') return cue(state.index)
      return cue(Math.max(0, state.index - (state.phase === 'finished' ? 0 : 1)))
    case 'jump':
      return event.index >= 0 && event.index <= last ? cue(event.index) : state
  }
}
