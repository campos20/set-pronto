import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import type { Job } from '../../api/client'
import { jobsApi, useApiMutation, useJobs } from '../../api/hooks'
import { Eta, ProgressBar } from '../../components/Progress'

function jobLabel(job: Job, t: TFunction): string {
  const label = String(job.payload.label ?? '')
  if (job.type === 'model_download') return t('jobs.type_model_download', { name: t(label) })
  return t(`jobs.type_${job.type}`, { name: label })
}

export function useActiveJobCount(): number {
  const jobs = useJobs()
  return (jobs.data ?? []).filter((j) => j.status === 'queued' || j.status === 'running').length
}

export function JobsPanel({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const jobs = useJobs()
  const cancel = useApiMutation(jobsApi.cancel)
  const retry = useApiMutation(jobsApi.retry)
  const list = (jobs.data ?? []).slice(0, 30)

  return (
    <aside className="jobs-panel" aria-label={t('jobs.title')}>
      <header className="row row-between">
        <h2>{t('jobs.title')}</h2>
        <button className="btn btn-small" onClick={onClose} aria-label={t('common.close')}>
          ✕
        </button>
      </header>
      {list.length === 0 && <p className="muted">{t('jobs.empty')}</p>}
      <ul className="jobs-list">
        {list.map((job) => (
          <li key={job.id} className={`job job-${job.status}`}>
            <div className="row row-between">
              <span className="job-label">{jobLabel(job, t)}</span>
              <span className="muted small">{t(`jobs.status_${job.status}`)}</span>
            </div>
            {job.status === 'running' && (
              <>
                <ProgressBar value={job.progress} label={jobLabel(job, t)} />
                <Eta seconds={job.eta_s} />
              </>
            )}
            {job.status === 'done' && job.result?.duplicate === true && <p className="muted small">{t('jobs.duplicate')}</p>}
            {job.status === 'failed' && (
              <p className="warning small">{t(`errors.${job.error_code}`, { defaultValue: t('errors.internal_error') })}</p>
            )}
            <div className="row">
              {(job.status === 'queued' || job.status === 'running') && (
                <button className="btn btn-small" onClick={() => cancel.mutate(job.id)}>
                  {t('common.cancel')}
                </button>
              )}
              {(job.status === 'failed' || job.status === 'cancelled') && (
                <button className="btn btn-small" onClick={() => retry.mutate(job.id)}>
                  {t('common.retry')}
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </aside>
  )
}
