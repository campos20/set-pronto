import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, errorCode } from '../../api/client'
import { useApiMutation, useJobs } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { ProgressBar } from '../../components/Progress'

const ACCEPTED_KEY = 'set-pronto.youtube-rights-accepted'

function rightsAccepted(): boolean {
  try {
    return localStorage.getItem(ACCEPTED_KEY) === '1'
  } catch {
    return false
  }
}

export function YoutubeImport() {
  const { t } = useTranslation()
  const [url, setUrl] = useState('')
  const [asking, setAsking] = useState(false)
  const importUrl = useApiMutation((c, u: string) => api<{ job_id: string }>(c, 'POST', '/songs/import-url', { url: u }))
  const jobs = useJobs()
  const active = (jobs.data ?? []).filter((j) => j.type === 'youtube_import' && (j.status === 'queued' || j.status === 'running'))
  const failed = (jobs.data ?? []).find((j) => j.type === 'youtube_import' && j.status === 'failed' && j.id === importUrl.data?.job_id)

  const submit = () => {
    if (!url.trim()) return
    if (!rightsAccepted()) {
      setAsking(true)
      return
    }
    importUrl.mutate(url.trim(), { onSuccess: () => setUrl('') })
  }

  return (
    <div className="youtube">
      <form
        className="row-inline"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <input
          className="text-input"
          type="url"
          inputMode="url"
          placeholder={t('youtube.placeholder')}
          aria-label={t('youtube.label')}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <button className="btn" type="submit" disabled={!url.trim() || importUrl.isPending}>
          {t('youtube.download')}
        </button>
      </form>
      {active.map((j) => (
        <div key={j.id} className="youtube-job">
          <span className="muted small">{j.status === 'queued' ? t('jobs.status_queued') : t('youtube.downloading')}</span>
          <ProgressBar value={j.status === 'running' ? j.progress : null} label={t('youtube.downloading')} />
        </div>
      ))}
      {(importUrl.error || failed) && (
        <p className="warning small" role="alert">
          {t(`errors.${failed?.error_code ?? errorCode(importUrl.error)}`, { defaultValue: t('errors.youtube_failed') })}
        </p>
      )}
      <ConfirmDialog
        open={asking}
        title={t('youtube.rights_title')}
        confirmLabel={t('youtube.rights_confirm')}
        onConfirm={() => {
          try {
            localStorage.setItem(ACCEPTED_KEY, '1')
          } catch {
            // storage unavailable: we will simply ask again next time
          }
          setAsking(false)
          importUrl.mutate(url.trim(), { onSuccess: () => setUrl('') })
        }}
        onCancel={() => setAsking(false)}
      >
        <p>{t('youtube.rights_body')}</p>
      </ConfirmDialog>
    </div>
  )
}
