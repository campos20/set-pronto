import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, errorCode, type Song } from '../../api/client'
import { jobsApi, songsApi, useApiMutation, useModels } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { Eta, ProgressBar } from '../../components/Progress'
import { formatBytes } from '../../lib/format'

type Mode = Song['separation_mode']

export function SeparationCard({ song }: { song: Song }) {
  const { t, i18n } = useTranslation()
  const s = song.separation
  const models = useModels()
  const update = useApiMutation(songsApi.update)
  const separate = useApiMutation(songsApi.separate)
  const cancel = useApiMutation(jobsApi.cancel)
  const retry = useApiMutation(jobsApi.retry)
  const [consent, setConsent] = useState<{ bytes: number } | null>(null)
  const [confirmCancel, setConfirmCancel] = useState(false)

  const model = models.data?.find((m) => m.id === s.model_id)
  const busy = s.status === 'queued' || s.status === 'running'
  const lowMemory = song.quality === 'best' && model?.low_memory_warning

  const start = async (allowDownload: boolean) => {
    try {
      await separate.mutateAsync({ id: song.id, allowDownload })
      setConsent(null)
    } catch (err) {
      if (err instanceof ApiError && err.errorCode === 'model_not_installed') {
        setConsent({ bytes: Number(err.details.download_bytes ?? 0) })
      }
    }
  }

  const stems = song.separation_mode === 'stems'
  const setMode = (mode: Mode) => update.mutate({ id: song.id, fields: { separation_mode: mode } })
  const modes: Mode[] = ['instrumental', 'keep_backing_vocals', 'stems', 'original']

  return (
    <section className="card" aria-labelledby="sep-title">
      <h3 id="sep-title">{t('separation.title')}</h3>

      <fieldset className="options" disabled={busy}>
        <legend className="sr-only">{t('separation.what')}</legend>
        {modes.map((mode) => (
          <label key={mode} className={`option ${song.separation_mode === mode ? 'checked' : ''}`}>
            <input type="radio" name={`mode-${song.id}`} checked={song.separation_mode === mode} onChange={() => setMode(mode)} />
            <span>
              <strong>{t(`separation.mode_${mode}`)}</strong>
              <span className="muted small">{t(`separation.mode_${mode}_hint`)}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {song.separation_mode !== 'original' && (
        <details className="advanced">
          <summary>{t('common.advanced')}</summary>
          <label className="row-inline">
            <span>{t('separation.quality')}</span>
            <select
              value={song.quality}
              disabled={busy}
              onChange={(e) => update.mutate({ id: song.id, fields: { quality: e.target.value as Song['quality'] } })}
            >
              <option value="fast">{t('separation.quality_fast')}</option>
              <option value="best">{t('separation.quality_best')}</option>
            </select>
          </label>
          {song.quality === 'best' && <p className="warning small">{lowMemory ? t('separation.best_low_memory') : t('separation.best_slow')}</p>}
        </details>
      )}

      {s.status === 'none' && (
        <button className="btn btn-primary btn-big" onClick={() => void start(false)} disabled={separate.isPending}>
          {t(`separation.start_${song.separation_mode}`)}
        </button>
      )}

      {busy && (
        <div className="busy">
          <p>
            {s.waiting_for_model
              ? t('separation.downloading_model')
              : s.status === 'queued'
                ? t('separation.queued')
                : t(stems ? 'separation.running_stems' : 'separation.running')}
          </p>
          <ProgressBar value={s.status === 'running' ? (s.progress ?? 0) : null} label={t(stems ? 'separation.running_stems' : 'separation.running')} />
          <div className="row row-between">
            {s.status === 'running' ? <Eta seconds={s.eta_s} /> : <span />}
            <button className="btn btn-small" onClick={() => setConfirmCancel(true)}>
              {t('common.cancel')}
            </button>
          </div>
          <p className="muted small">{t('separation.keep_working')}</p>
        </div>
      )}

      {s.status === 'ready' && <p className="ok">✓ {t(stems ? 'separation.done_stems' : 'separation.done')}</p>}

      {s.status === 'failed' && (
        <div className="error-box" role="alert">
          <p>{t(`errors.${s.error_code}`, { defaultValue: t('errors.separation_failed') })}</p>
          <button className="btn btn-primary" onClick={() => s.job_id && retry.mutate(s.job_id)}>
            {t('common.retry')}
          </button>
        </div>
      )}

      {(separate.error && errorCode(separate.error) !== 'model_not_installed') || update.error ? (
        <p className="warning small" role="alert">
          {t(`errors.${errorCode(separate.error ?? update.error)}`, { defaultValue: t('errors.internal_error') })}
        </p>
      ) : null}

      <ConfirmDialog
        open={consent !== null}
        title={t('separation.consent_title')}
        confirmLabel={t(stems ? 'separation.consent_confirm_stems' : 'separation.consent_confirm', { size: formatBytes(consent?.bytes ?? 0, i18n.language) })}
        onConfirm={() => void start(true)}
        onCancel={() => setConsent(null)}
      >
        <p>{t(stems ? 'separation.consent_body_stems' : 'separation.consent_body', { size: formatBytes(consent?.bytes ?? 0, i18n.language) })}</p>
        {model && <p className="muted small">{t(model.label_key)}</p>}
        <p className="muted small">{t('separation.consent_once')}</p>
      </ConfirmDialog>

      <ConfirmDialog
        open={confirmCancel}
        title={t('separation.cancel_title')}
        confirmLabel={t('separation.cancel_confirm')}
        danger
        onConfirm={() => {
          if (s.job_id) cancel.mutate(s.job_id)
          setConfirmCancel(false)
        }}
        onCancel={() => setConfirmCancel(false)}
      >
        <p>{t('separation.cancel_body')}</p>
      </ConfirmDialog>
    </section>
  )
}
