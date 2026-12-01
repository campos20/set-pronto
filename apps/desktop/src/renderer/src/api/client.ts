import type { components } from './schema'

export type SystemInfo = components['schemas']['SystemInfo']

export class ApiError extends Error {
  constructor(
    public readonly errorCode: string,
    public readonly status: number
  ) {
    super(errorCode)
  }
}

export type Connection = { baseUrl: string; token: string }

export async function apiGet<T>(conn: Connection, path: string): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${conn.baseUrl}${path}`, { headers: { 'X-Set-Pronto-Token': conn.token } })
  } catch {
    throw new ApiError('network', 0)
  }
  if (!res.ok) {
    let code = 'internal_error'
    try {
      const body = (await res.json()) as { error_code?: string }
      if (body.error_code) code = body.error_code
    } catch {
      // non-JSON error body
    }
    throw new ApiError(code, res.status)
  }
  return (await res.json()) as T
}
