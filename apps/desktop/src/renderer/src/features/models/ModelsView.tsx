import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { errorCode, type Model } from '../../api/client'
import { jobsApi, keys, modelsApi, useApiMutation, useJobs, useModels } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { Eta, ProgressBar } from '../../components/Progress'
import { formatBytes } from '../../lib/format'

const INVALIDATE = [keys.models, keys.jobs, keys.songs] as const

function ModelCard({ model }: { model: Model }) {
  const { t, i18n } = useTranslation()
  const jobs = useJobs()
  const download = useApiMutation(modelsApi.download, INVALIDATE)
  const remove = useApiMutation(modelsApi.remove, INVALIDATE)
  const cancel = useApiMutation(jobsApi.cancel, INVALIDATE)
  const [confirm, setConfirm] = useState<'download' | 'delete' | null>(null)
  const job = jobs.data?.find((j) => j.id === model.download_job_id)
  const size = formatBytes(model.download_bytes, i18n.language)

  return (
    <li className="card model-card">
      <div className="row row-between">
        <div>
          <h3>{t(model.label_key)}</h3>
          <p className="muted small">
            {t(`models.mode_${model.mode}`)} · {t(`models.tier_${model.tier}`)} · {model.arch}
          </p>
        </div>
        {model.installed ? (
          <span className="chip chip-ok">✓ {t('models.installed', { size: formatBytes(model.size_on_disk, i18n.language) })}</span>
        ) : (
          <span className="chip">{t('models.not_installed', { size })}</span>
        )}
      </div>

      {model.low_memory_warning && <p className="warning small">{t('models.low_memory')}</p>}

      {job ? (
        <div className="busy">
          <ProgressBar value={job.status === 'running' ? job.progress : null} label={t('models.downloading')} />
          <div className="row row-between">
            {job.status === 'running' ? <Eta seconds={job.eta_s} /> : <span className="muted">{t('jobs.status_queued')}</span>}
            <button className="btn btn-small" onClick={() => cancel.mutate(job.id)}>
              {t('common.cancel')}
            </button>
          </div>
        </div>
      ) : (
        <div className="row">
          {model.installed ? (
            <button className="btn btn-small" onClick={() => setConfirm('delete')}>
              {t('models.delete')}
            </button>
          ) : (
            <button className="btn btn-primary btn-small" onClick={() => setConfirm('download')}>
              {t('models.download', { size })}
            </button>
          )}
          <a className="link small" href={model.source_url} target="_blank" rel="noreferrer">
            {t('models.source')}
          </a>
        </div>
      )}
      <p className="muted tiny">{t('models.license', { license: model.license })}</p>
      {(download.error || remove.error) && (
        <p className="warning small" role="alert">
          {t(`errors.${errorCode(download.error ?? remove.error)}`, { defaultValue: t('errors.internal_error') })}
        </p>
      )}

      <ConfirmDialog
        open={confirm === 'download'}
        title={t('models.download_title')}
        confirmLabel={t('models.download', { size })}
        onConfirm={() => {
          setConfirm(null)
          download.mutate(model.id)
        }}
        onCancel={() => setConfirm(null)}
      >
        <p>{t('models.download_body', { size })}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === 'delete'}
        title={t('models.delete_title')}
        confirmLabel={t('models.delete')}
        danger
        onConfirm={() => {
          setConfirm(null)
          remove.mutate(model.id)
        }}
        onCancel={() => setConfirm(null)}
      >
        <p>{t('models.delete_body', { size })}</p>
      </ConfirmDialog>
    </li>
  )
}

export function ModelsView() {
  const { t, i18n } = useTranslation()
  const models = useModels()
  const used = (models.data ?? []).reduce((sum, m) => sum + m.size_on_disk, 0)
  return (
    <div className="page">
      <h2>{t('models.title')}</h2>
      <p className="muted">{t('models.intro')}</p>
      <p className="muted small">{t('models.disk_used', { size: formatBytes(used, i18n.language) })}</p>
      {models.error && <p className="warning">{t(`errors.${errorCode(models.error)}`)}</p>}
      <ul className="model-grid">
        {(models.data ?? []).map((m) => (
          <ModelCard key={m.id} model={m} />
        ))}
      </ul>
    </div>
  )
}
