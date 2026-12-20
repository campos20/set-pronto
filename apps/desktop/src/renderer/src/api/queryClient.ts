import { QueryClient } from '@tanstack/react-query'

/**
 * The backend runs on this computer, so requests must work without internet (a stage often has none).
 * React Query's default network mode silently pauses queries and mutations while the system is offline.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: 1, refetchOnWindowFocus: false, networkMode: 'always' },
      mutations: { networkMode: 'always' }
    }
  })
}
