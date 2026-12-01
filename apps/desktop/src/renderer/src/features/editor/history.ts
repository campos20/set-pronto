// Undo/redo for the editor (unit-tested). A drag produces many updates; `transient` updates
// replace the present without creating history, and `commit` records the drag as one step.

export type History<T> = { past: T[]; present: T; future: T[]; dragStart: T | null }

export type HistoryAction<T> =
  | { type: 'set'; value: T } // one undoable step
  | { type: 'transient'; value: T } // live update during a drag
  | { type: 'commit' } // end of drag
  | { type: 'undo' }
  | { type: 'redo' }
  | { type: 'reset'; value: T }

const LIMIT = 200

export function initHistory<T>(value: T): History<T> {
  return { past: [], present: value, future: [], dragStart: null }
}

export function historyReducer<T>(h: History<T>, action: HistoryAction<T>): History<T> {
  switch (action.type) {
    case 'set':
      if (action.value === h.present) return h
      return { past: [...h.past, h.present].slice(-LIMIT), present: action.value, future: [], dragStart: null }
    case 'transient':
      return { ...h, present: action.value, dragStart: h.dragStart ?? h.present }
    case 'commit':
      if (h.dragStart === null || h.dragStart === h.present) return { ...h, dragStart: null }
      return { past: [...h.past, h.dragStart].slice(-LIMIT), present: h.present, future: [], dragStart: null }
    case 'undo': {
      if (!h.past.length) return h
      const previous = h.past[h.past.length - 1]
      return { past: h.past.slice(0, -1), present: previous, future: [h.present, ...h.future], dragStart: null }
    }
    case 'redo': {
      if (!h.future.length) return h
      const [next, ...rest] = h.future
      return { past: [...h.past, h.present], present: next, future: rest, dragStart: null }
    }
    case 'reset':
      return initHistory(action.value)
  }
}
