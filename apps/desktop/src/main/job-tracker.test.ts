import { describe, expect, it } from 'vitest'
import { JobTracker } from './job-tracker'

describe('JobTracker', () => {
  it('keeps awake while jobs are active and summarizes the batch at the end', () => {
    const t = new JobTracker()
    expect(t.keepAwake).toBe(false)
    expect(t.update({ id: 'a', type: 'separate', status: 'queued' })).toBeNull()
    expect(t.update({ id: 'b', type: 'separate', status: 'queued' })).toBeNull()
    expect(t.keepAwake).toBe(true)
    expect(t.update({ id: 'a', type: 'separate', status: 'done' })).toBeNull()
    expect(t.update({ id: 'b', type: 'separate', status: 'failed' })).toEqual({ done: 1, failed: 1 })
    expect(t.keepAwake).toBe(false)
  })

  it('does not notify for cancelled-only batches or unknown jobs', () => {
    const t = new JobTracker()
    t.update({ id: 'a', type: 'import', status: 'running' })
    expect(t.update({ id: 'a', type: 'import', status: 'cancelled' })).toBeNull()
    expect(t.update({ id: 'zzz', type: 'import', status: 'done' })).toBeNull()
  })

  it('reset keeps only active jobs', () => {
    const t = new JobTracker()
    t.reset([
      { id: 'a', type: 'import', status: 'done' },
      { id: 'b', type: 'separate', status: 'running' }
    ])
    expect(t.keepAwake).toBe(true)
    expect(t.update({ id: 'b', type: 'separate', status: 'done' })).toEqual({ done: 1, failed: 0 })
  })
})
