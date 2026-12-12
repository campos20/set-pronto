import type { components } from './schema'

type S = components['schemas']
export type SystemInfo = S['SystemInfo']
export type Song = S['Song']
export type SongUpdate = S['SongUpdate']
export type PracticeSettings = S['PracticeSettings']
export type SongInfo = S['SongInfo']
export type Model = S['Model']
export type Job = S['Job']
export type TimeSignature = NonNullable<S['LeadSheetRequest']['time_signature']>
export type ImportResult = S['ImportResult']
export type SeparationRequestResult = S['SeparationRequestResult']
export type Stem = 'original' | 'instrumental' | 'vocals' | 'drums' | 'bass' | 'other' | 'edit_base' | 'final'
export type Setlist = S['Setlist']
export type SetlistItem = S['SetlistItem']
export type SetlistSummary = S['SetlistSummary']
export type SetlistUpdate = S['SetlistUpdate']
export type SetlistItemIn = S['SetlistItemIn']

export class ApiError extends Error {
  constructor(
    public readonly errorCode: string,
    public readonly status: number,
    public readonly details: Record<string, unknown> = {}
  ) {
    super(errorCode)
  }
}

export type Connection = { baseUrl: string; token: string }

export async function api<T>(conn: Connection, method: string, path: string, body?: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${conn.baseUrl}${path}`, {
      method,
      headers: {
        'X-Set-Pronto-Token': conn.token,
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {})
      },
      body: body !== undefined ? JSON.stringify(body) : undefined
    })
  } catch {
    throw new ApiError('network', 0)
  }
  if (!res.ok) {
    let code = 'internal_error'
    let details: Record<string, unknown> = {}
    try {
      const data = (await res.json()) as { error_code?: string; details?: Record<string, unknown> }
      if (data.error_code) code = data.error_code
      details = data.details ?? {}
    } catch {
      // non-JSON error body
    }
    throw new ApiError(code, res.status, details)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export const apiGet = <T>(conn: Connection, path: string) => api<T>(conn, 'GET', path)

/** URL usable by <audio> (which cannot send headers): token goes in the query string. */
export function mediaUrl(conn: Connection, path: string): string {
  const sep = path.includes('?') ? '&' : '?'
  return `${conn.baseUrl}${path}${sep}token=${encodeURIComponent(conn.token)}`
}

export function errorCode(err: unknown): string {
  return err instanceof ApiError ? err.errorCode : 'internal_error'
}
