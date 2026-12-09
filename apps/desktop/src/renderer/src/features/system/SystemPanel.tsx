import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, apiGet, errorCode, type SystemInfo } from '../../api/client'
import { useApiMutation, useConnection, useJobs } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { ProgressBar } from '../../components/Progress'
import { LANGUAGES, setLanguage, type LanguageCode } from '../../i18n'
import { formatBytes } from '../../lib/format'
import { isPrerelease, useAppInfo } from './useAppInfo'
import { useUpdates } from './useUpdates'

const PLATFORMS: Record<string, string> = { darwin: 'macOS', win32: 'Windows', linux: 'Linux' }

type Storage = { library_bytes: number; models_bytes: number; cleanable_bytes: number }
type Downloader = { version: string | null; updated: boolean }

export function SystemPanel() {
  const { t, i18n } = useTranslation()
  const conn = useConnection()
  const qc = useQueryClient()
  const storage = useQuery({ queryKey: ['storage'], queryFn: () => apiGet<Storage>(conn, '/system/storage') })
  const downloader = useQuery({ queryKey: ['downloader'], queryFn: () => apiGet<Downloader>(conn, '/system/downloader') })
  const jobs = useJobs()
  const updates = useUpdates()
  const appInfo = useAppInfo()
  const [confirmClean, setConfirmClean] = useState(false)
  const [copied, setCopied] = useState(false)
  const cleanup = useApiMutation((c) => api<{ freed_bytes: number }>(c, 'POST', '/system/cleanup'), [['storage']])
  const updateDl = useApiMutation((c) => api<{ job_id: string }>(c, 'POST', '/system/downloader/update'), [['jobs']])
  const dlJob = jobs.data?.find((j) => j.type === 'update_downloader' && j.id === updateDl.data?.job_id)
  const dlBusy = dlJob && (dlJob.status === 'queued' || dlJob.status === 'running')
  const dlDone = dlJob?.status === 'done'
  useEffect(() => {
    if (dlDone) void qc.invalidateQueries({ queryKey: ['downloader'] })
  }, [dlDone, qc])
  const size = (b?: number) => formatBytes(b ?? 0, i18n.language)

  const copyDiagnostics = async () => {
    const info = await apiGet<SystemInfo>(conn, '/system/info').catch(() => null)
    const app = await window.setPronto.getAppInfo()
    const lines = [
      `Set Pronto ${app.version} (${app.platform}/${app.arch}${app.isPackaged ? '' : ', dev'})`,
      `Backend ${info?.version ?? '?'} · Python ${info?.python ?? '?'} · schema v${info?.schema_version ?? '?'}`,
      `Device: ${info?.device.kind ?? '?'} (${info?.device.name ?? '?'}) torch ${info?.device.torch_version ?? '?'}`,
      `Downloader: yt-dlp ${downloader.data?.version ?? '?'}${downloader.data?.updated ? ' (updated)' : ''}`,
      `Library: ${size(storage.data?.library_bytes)} · Models: ${size(storage.data?.models_bytes)}`,
      `Update: ${updates.status}`,
      `Logs: ${info?.log_dir ?? '?'}`
    ]
    await window.setPronto.copyText(lines.join('\n'))
    setCopied(true)
    window.setTimeout(() => setCopied(false), 3000)
  }

  return (
    <div className="system-grid">
      <section className="card about" aria-labelledby="about-title">
        <h3 id="about-title">{t('about.title')}</h3>
        <p className="about-version">
          <strong>{t('about.version', { version: appInfo?.version ?? '…' })}</strong>
          {appInfo && !appInfo.isPackaged && <span className="chip">{t('about.development')}</span>}
          {appInfo && isPrerelease(appInfo.version) && <span className="chip">{t('about.prerelease')}</span>}
        </p>
        {appInfo && (
          <p className="muted small">
            {PLATFORMS[appInfo.platform] ?? appInfo.platform} · {appInfo.platform === 'darwin' && appInfo.arch === 'arm64' ? 'Apple Silicon' : appInfo.arch} ·{' '}
            {t('about.license')}
          </p>
        )}
        <p className="muted small" role="status">
          {t(`updates.status_${updates.status}`, { version: 'version' in updates ? updates.version : '', percent: 'percent' in updates ? updates.percent : 0 })}
        </p>
        <div className="row">
          <button
            className="btn"
            onClick={() => void window.setPronto.checkForUpdates()}
            disabled={updates.status === 'disabled' || updates.status === 'checking' || updates.status === 'downloading'}
          >
            {t('updates.check')}
          </button>
          {updates.status === 'ready' && updates.canRestart && (
            <button className="btn btn-primary" onClick={() => void window.setPronto.installUpdate()}>
              {t('updates.restart')}
            </button>
          )}
          {updates.status === 'available' && updates.mode === 'notify' && (
            <button className="btn btn-primary" onClick={() => void window.setPronto.openReleasePage()}>
              {t('updates.download_page')}
            </button>
          )}
        </div>
      </section>

      <section className="card">
        <h3>
          <label htmlFor="language-select">{t('settings.language')}</label>
        </h3>
        <select id="language-select" value={i18n.language} onChange={(e) => setLanguage(e.target.value as LanguageCode)}>
          {LANGUAGES.map((l) => (
            <option key={l.code} value={l.code}>
              {l.label}
            </option>
          ))}
        </select>
      </section>

      <section className="card">
        <h3>{t('system.storage')}</h3>
        <p className="muted small">{t('system.storage_usage', { library: size(storage.data?.library_bytes), models: size(storage.data?.models_bytes) })}</p>
        <div className="row">
          <button className="btn" onClick={() => void window.setPronto.openLibraryFolder()}>
            {t('status.open_library')}
          </button>
          <button className="btn" disabled={!storage.data?.cleanable_bytes || cleanup.isPending} onClick={() => setConfirmClean(true)}>
            {storage.data?.cleanable_bytes ? t('system.cleanup', { size: size(storage.data.cleanable_bytes) }) : t('system.cleanup_nothing')}
          </button>
        </div>
        {cleanup.data && <p className="ok small">✓ {t('system.cleaned', { size: size(cleanup.data.freed_bytes) })}</p>}
        {cleanup.error && <p className="warning small">{t(`errors.${errorCode(cleanup.error)}`, { defaultValue: t('errors.internal_error') })}</p>}
      </section>

      <section className="card">
        <h3>{t('system.downloader')}</h3>
        <p className="muted small">
          {t('system.downloader_version', { version: downloader.data?.version ?? '–' })}
          {downloader.data?.updated ? ` · ${t('system.downloader_updated')}` : ''}
        </p>
        <p className="muted small">{t('system.downloader_hint')}</p>
        <button className="btn" onClick={() => updateDl.mutate(undefined)} disabled={!!dlBusy}>
          {t('system.downloader_update')}
        </button>
        {dlBusy && <ProgressBar value={dlJob?.status === 'running' ? dlJob.progress : null} label={t('system.downloader_update')} />}
        {dlJob?.status === 'done' && (
          <p className="ok small">✓ {dlJob.result?.updated ? t('system.downloader_now', { version: String(dlJob.result.version) }) : t('system.downloader_latest')}</p>
        )}
        {dlJob?.status === 'failed' && <p className="warning small">{t(`errors.${dlJob.error_code}`, { defaultValue: t('errors.internal_error') })}</p>}
      </section>

      <section className="card">
        <h3>{t('system.help')}</h3>
        <p className="muted small">{t('system.help_hint')}</p>
        <div className="row">
          <button className="btn" onClick={() => void copyDiagnostics()}>
            {copied ? `✓ ${t('system.copied')}` : t('system.copy_diagnostics')}
          </button>
          <button className="btn" onClick={() => void window.setPronto.openLogs()}>
            {t('status.open_logs')}
          </button>
        </div>
      </section>

      <ConfirmDialog
        open={confirmClean}
        title={t('system.cleanup_title')}
        confirmLabel={t('system.cleanup_confirm')}
        onConfirm={() => {
          setConfirmClean(false)
          cleanup.mutate(undefined)
        }}
        onCancel={() => setConfirmClean(false)}
      >
        <p>{t('system.cleanup_body', { size: size(storage.data?.cleanable_bytes) })}</p>
      </ConfirmDialog>
    </div>
  )
}
