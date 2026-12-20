import { MutationObserver, onlineManager, QueryObserver } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from './queryClient'

describe('without internet', () => {
  beforeEach(() => onlineManager.setOnline(false))
  afterEach(() => onlineManager.setOnline(true))

  it('still reads from the local backend', async () => {
    const client = createQueryClient()
    const observer = new QueryObserver(client, { queryKey: ['setlist', 'a'], queryFn: async () => 'data' })
    const unsubscribe = observer.subscribe(() => {})
    await vi.waitFor(() => expect(observer.getCurrentResult().data).toBe('data'))
    unsubscribe()
    client.clear()
  })

  it('still saves to the local backend', async () => {
    const client = createQueryClient()
    const save = vi.fn(async () => 'saved')
    const observer = new MutationObserver(client, { mutationFn: save })
    void observer.mutate()
    await vi.waitFor(() => expect(save).toHaveBeenCalledOnce())
    client.clear()
  })
})
