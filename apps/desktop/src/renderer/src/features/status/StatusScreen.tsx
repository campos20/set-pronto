import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { ApiError, apiGet, type SystemInfo } from '../../api/client'
import { useBackend } from '../../api/useBackend'

function deviceLabel(t: TFunction, info?: SystemInfo) {
  const d = info?.device
  if (!d || d.status === 'detecting') return t('status.device_detecting')
  if (d.kind === 'mps') return t('status.device_mps')
  if (d.kind === 'cuda') return t('status.device_cuda', { name: d.name })
  return t('status.device_cpu')
}

function ErrorPanel({ code }: { code: string }) {
  const { t } = useTranslation()
  return (
    <div className="panel panel-error" role="alert">
      <p className="panel-title">{t(`errors.${code}`, { defaultValue: t('errors.internal_error') })}</p>
      <p className="muted">{t('errors.generic_hint')}</p>
      <div className="row">
        <button className="btn btn-primary" onClick={() => void window.setPronto.restartBackend()}>
          {t('status.retry')}
        </button>
        <button className="btn" onClick={() => void window.setPronto.openLogs()}>
          {t('status.open_logs')}
        </button>
      </div>
    </div>
  )
}

export function StatusScreen() {
  const { t } = useTranslation()
  const backend = useBackend()
  const conn = backend.status === 'ready' ? backend : null

  const info = useQuery({
    queryKey: ['system-info', conn?.baseUrl],
    queryFn: () => apiGet<SystemInfo>(conn!, '/system/info'),
    enabled: conn !== null,
    // Device detection runs in the background on the backend; poll until it is done.
    refetchInterval: (q) => (q.state.data?.device.status === 'ready' ? false : 1000)
  })

  if (backend.status === 'error') return <ErrorPanel code={backend.errorCode} />
  if (info.error) return <ErrorPanel code={info.error instanceof ApiError ? info.error.errorCode : 'internal_error'} />

  if (backend.status === 'starting' || !info.data) {
    return (
      <div className="panel" aria-busy="true">
        <div className="spinner" aria-hidden="true" />
        <p className="panel-title">{t('status.starting')}</p>
        <p className="muted">{t('status.starting_hint')}</p>
      </div>
    )
  }

  const deviceReady = info.data.device.status === 'ready'
  return (
    <div className="panel">
      <p className="panel-title">{deviceReady ? `✓ ${t('status.ready')}` : t('status.title')}</p>
      <dl className="checks">
        <dt>{t('status.engine')}</dt>
        <dd>✓ {t('status.engine_ok', { version: info.data.version })}</dd>
        <dt>{t('status.device')}</dt>
        <dd>
          {deviceReady ? '✓ ' : ''}
          {deviceLabel(t, info.data)}
        </dd>
        <dt>{t('status.library')}</dt>
        <dd className="path">{info.data.library_dir}</dd>
      </dl>
    </div>
  )
}
