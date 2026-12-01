import { useEffect, useState } from 'react'
import type { UpdateState } from '../../../../shared/types'

export function useUpdates(): UpdateState {
  const [state, setState] = useState<UpdateState>({ status: 'idle', canRestart: false })
  useEffect(() => {
    let active = true
    void window.setPronto.getUpdateState().then((s) => active && setState(s))
    const off = window.setPronto.onUpdateState(setState)
    return () => {
      active = false
      off()
    }
  }, [])
  return state
}
