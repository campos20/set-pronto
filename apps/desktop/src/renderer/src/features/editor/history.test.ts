import { describe, expect, it } from 'vitest'
import { historyReducer as r, initHistory } from './history'

describe('history', () => {
  it('undoes and redoes steps', () => {
    let h = initHistory(1)
    h = r(h, { type: 'set', value: 2 })
    h = r(h, { type: 'set', value: 3 })
    h = r(h, { type: 'undo' })
    expect(h.present).toBe(2)
    h = r(h, { type: 'redo' })
    expect(h.present).toBe(3)
    h = r(h, { type: 'undo' })
    h = r(h, { type: 'set', value: 9 })
    expect(h.future).toEqual([])
  })
  it('records a drag as a single step', () => {
    let h = initHistory(0)
    for (const v of [1, 2, 3]) h = r(h, { type: 'transient', value: v })
    h = r(h, { type: 'commit' })
    expect(h.past).toEqual([0])
    expect(r(h, { type: 'undo' }).present).toBe(0)
  })
  it('ignores undo with no history', () => {
    const h = initHistory('a')
    expect(r(h, { type: 'undo' })).toBe(h)
  })
})
