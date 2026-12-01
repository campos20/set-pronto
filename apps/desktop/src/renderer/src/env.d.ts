/// <reference types="vite/client" />
import type { SetProntoBridge } from '../../shared/types'

declare global {
  interface Window {
    setPronto: SetProntoBridge
  }
}
