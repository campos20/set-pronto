import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect } from 'react'
import {
  api,
  apiGet,
  type Connection,
  type Job,
  type Model,
  type Setlist,
  type SetlistItemIn,
  type SetlistSummary,
  type SetlistUpdate,
  type Song,
  type SongInfo,
  type SongUpdate,
  type TimeSignature
} from './client'

export const ConnectionContext = createContext<Connection | null>(null)

export function useConnection(): Connection {
  const conn = useContext(ConnectionContext)
  if (!conn) throw new Error('useConnection outside a ready backend')
  return conn
}

export const keys = {
  songs: ['songs'] as const,
  models: ['models'] as const,
  jobs: ['jobs'] as const,
  info: (id: string) => ['info', id] as const,
  setlists: ['setlists'] as const,
  setlist: (id: string) => ['setlist', id] as const
}

export function useSongs() {
  const conn = useConnection()
  return useQuery({ queryKey: keys.songs, queryFn: () => apiGet<Song[]>(conn, '/songs') })
}

/** Key, tuning and other facts about a song (asking for them starts the analysis if needed). */
export function useSongInfo(songId: string) {
  const conn = useConnection()
  return useQuery({
    queryKey: keys.info(songId),
    queryFn: () => apiGet<SongInfo>(conn, `/songs/${songId}/info`),
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 3000 : false)
  })
}

export function useModels() {
  const conn = useConnection()
  return useQuery({ queryKey: keys.models, queryFn: () => apiGet<Model[]>(conn, '/models') })
}

export function useJobs() {
  const conn = useConnection()
  return useQuery({ queryKey: keys.jobs, queryFn: () => apiGet<Job[]>(conn, '/jobs') })
}

export function useSetlists() {
  const conn = useConnection()
  return useQuery({ queryKey: keys.setlists, queryFn: () => apiGet<SetlistSummary[]>(conn, '/setlists') })
}

export function useSetlist(id: string | null) {
  const conn = useConnection()
  return useQuery({
    queryKey: keys.setlist(id ?? ''),
    queryFn: () => apiGet<Setlist>(conn, `/setlists/${id}`),
    enabled: !!id,
    // Per-song progress while preparing (job events also refresh it).
    refetchInterval: (q) => (q.state.data?.preparing ? 1500 : false)
  })
}

export const setlistsApi = {
  create: (conn: Connection, name: string) => api<Setlist>(conn, 'POST', '/setlists', { name }),
  update: (conn: Connection, v: { id: string; fields: SetlistUpdate }) => api<Setlist>(conn, 'PATCH', `/setlists/${v.id}`, v.fields),
  remove: (conn: Connection, id: string) => api(conn, 'DELETE', `/setlists/${id}`),
  duplicate: (conn: Connection, v: { id: string; name: string }) => api<Setlist>(conn, 'POST', `/setlists/${v.id}/duplicate`, { name: v.name }),
  setItems: (conn: Connection, v: { id: string; items: SetlistItemIn[] }) => api<Setlist>(conn, 'PUT', `/setlists/${v.id}/items`, { items: v.items }),
  prepare: (conn: Connection, v: { id: string; allowDownload: boolean }) =>
    api<{ queued: number }>(conn, 'POST', `/setlists/${v.id}/prepare`, { allow_download: v.allowDownload }),
  exportTo: (conn: Connection, v: { id: string; destDir: string; format: string; itemIds?: string[]; stems?: boolean; stemLabels?: Record<string, string> }) =>
    api<{ job_id: string }>(conn, 'POST', `/setlists/${v.id}/export`, {
      dest_dir: v.destDir,
      format: v.format,
      item_ids: v.itemIds,
      stems: v.stems ?? false,
      stem_labels: v.stemLabels ?? {}
    })
}

export const SETLIST_KEYS = [keys.setlists, ['setlist'], keys.songs, keys.jobs] as const

export function useApiMutation<TVars, TResult = unknown>(
  fn: (conn: Connection, vars: TVars) => Promise<TResult>,
  invalidate: readonly (readonly string[])[] = [keys.songs, keys.jobs]
) {
  const conn = useConnection()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (vars: TVars) => fn(conn, vars),
    onSettled: () => invalidate.forEach((k) => void qc.invalidateQueries({ queryKey: k }))
  })
}

export const songsApi = {
  importPaths: (conn: Connection, paths: string[]) => api(conn, 'POST', '/songs/import', { paths }),
  update: (conn: Connection, v: { id: string; fields: SongUpdate }) => api<Song>(conn, 'PATCH', `/songs/${v.id}`, v.fields),
  remove: (conn: Connection, id: string) => api(conn, 'DELETE', `/songs/${id}`),
  separate: (conn: Connection, v: { id: string; allowDownload: boolean }) =>
    api(conn, 'POST', `/songs/${v.id}/separate`, { allow_download: v.allowDownload }),
  saveOriginal: (conn: Connection, v: { id: string; destPath: string }) =>
    api<{ path: string }>(conn, 'POST', `/songs/${v.id}/save-original`, { dest_path: v.destPath }),
  leadsheet: (conn: Connection, v: { id: string; destPath: string; allowDownload: boolean; timeSignature: TimeSignature }) =>
    api<{ status: string; job_id: string }>(conn, 'POST', `/songs/${v.id}/leadsheet`, {
      dest_path: v.destPath,
      allow_download: v.allowDownload,
      time_signature: v.timeSignature
    })
}

export const modelsApi = {
  download: (conn: Connection, id: string) => api(conn, 'POST', `/models/${id}/download`),
  remove: (conn: Connection, id: string) => api(conn, 'DELETE', `/models/${id}`)
}

export const jobsApi = {
  cancel: (conn: Connection, id: string) => api(conn, 'POST', `/jobs/${id}/cancel`),
  retry: (conn: Connection, id: string) => api(conn, 'POST', `/jobs/${id}/retry`)
}

type BackendEvent =
  | { type: 'job'; job: Job }
  | { type: 'job_progress'; job_id: string; progress: number; eta_s: number | null }
  | { type: 'library_changed' }

function applyEvent(qc: QueryClient, event: BackendEvent): void {
  if (event.type === 'job_progress') {
    qc.setQueryData<Job[]>(keys.jobs, (jobs) =>
      jobs?.map((j) => (j.id === event.job_id ? { ...j, progress: event.progress, eta_s: event.eta_s } : j))
    )
    const tick = { status: 'running' as const, progress: event.progress, eta_s: event.eta_s }
    qc.setQueryData<Song[]>(keys.songs, (songs) =>
      songs?.map((s) => {
        if (s.separation.job_id === event.job_id) return { ...s, separation: { ...s.separation, ...tick } }
        if (s.stretched.job_id === event.job_id) return { ...s, stretched: { ...s.stretched, ...tick } }
        if (s.final.job_id === event.job_id) return { ...s, final: { ...s.final, ...tick } }
        if (s.practice.audio.job_id === event.job_id) return { ...s, practice: { ...s.practice, audio: { ...s.practice.audio, ...tick } } }
        if (s.leadsheet.job_id === event.job_id) return { ...s, leadsheet: { ...s.leadsheet, ...tick } }
        return s
      })
    )
    return
  }
  if (event.type === 'job') {
    const job = event.job
    qc.setQueryData<Job[]>(keys.jobs, (jobs) => {
      if (!jobs) return jobs
      const rest = jobs.filter((j) => j.id !== job.id)
      return [job, ...rest]
    })
    if (['separate', 'import', 'render', 'analyze', 'leadsheet'].includes(job.type)) void qc.invalidateQueries({ queryKey: keys.songs })
    if (['separate', 'render', 'model_download'].includes(job.type)) {
      void qc.invalidateQueries({ queryKey: keys.setlists })
      void qc.invalidateQueries({ queryKey: ['setlist'] })
    }
    if (job.type === 'analyze' && job.status === 'done') void qc.invalidateQueries({ queryKey: ['beats'] })
    // The lead sheet's chords tell the key better than the first analysis.
    if (['analyze', 'leadsheet'].includes(job.type) && job.status !== 'running') void qc.invalidateQueries({ queryKey: ['info'] })
    if (job.type === 'model_download') {
      void qc.invalidateQueries({ queryKey: keys.models })
      void qc.invalidateQueries({ queryKey: keys.songs })
    }
    return
  }
  void qc.invalidateQueries({ queryKey: keys.songs })
}

/** Live updates from the backend (EventSource reconnects by itself). */
export function useBackendEvents(conn: Connection | null): void {
  const qc = useQueryClient()
  useEffect(() => {
    if (!conn) return
    const source = new EventSource(`${conn.baseUrl}/events?token=${encodeURIComponent(conn.token)}`)
    source.onmessage = (msg) => {
      try {
        applyEvent(qc, JSON.parse(msg.data) as BackendEvent)
      } catch {
        // ignore malformed events
      }
    }
    // After a reconnect, refresh everything we may have missed.
    source.onopen = () => void qc.invalidateQueries()
    return () => source.close()
  }, [conn, qc])
}
