import { useEffect, useState } from 'react'
import type { BackendState } from '../../../shared/types'

/** Live sidecar state from the main process (starting → ready | error). */
export function useBackend(): BackendState {
  const [state, setState] = useState<BackendState>({ status: 'starting' })
  useEffect(() => {
    let active = true
    void window.setPronto.getBackendState().then((s) => active && setState(s))
    const unsubscribe = window.setPronto.onBackendState(setState)
    return () => {
      active = false
      unsubscribe()
    }
  }, [])
  return state
}
