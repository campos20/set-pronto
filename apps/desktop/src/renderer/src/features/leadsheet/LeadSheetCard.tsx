import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, errorCode, type Song, type TimeSignature } from '../../api/client'
import { jobsApi, songsApi, useApiMutation } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { Eta, ProgressBar } from '../../components/Progress'
import { formatBytes } from '../../lib/format'

const TIME_SIGNATURES: TimeSignature[] = ['auto', '4/4', '3/4', '6/8']

/** Lead sheet (MusicXML with chords, bars and sections) for the song, saved where the user wants. */
export function LeadSheetCard({ song }: { song: Song }) {
  const { t, i18n } = useTranslation()
  const ls = song.leadsheet
  const create = useApiMutation(songsApi.leadsheet)
  const cancel = useApiMutation(jobsApi.cancel)
  const [consent, setConsent] = useState<{ bytes: number; destPath: string } | null>(null)
  const [openFailed, setOpenFailed] = useState(false)
  const [timeSignature, setTimeSignature] = useState<TimeSignature>('auto')
  const busy = ls.status === 'queued' || ls.status === 'running'

  const request = async (destPath: string, allowDownload: boolean) => {
    try {
      await create.mutateAsync({ id: song.id, destPath, allowDownload, timeSignature })
      setConsent(null)
    } catch (err) {
      if (err instanceof ApiError && err.errorCode === 'model_not_installed') {
        setConsent({ bytes: Number(err.details.download_bytes ?? 0), destPath })
      }
    }
  }

  const start = async () => {
    setOpenFailed(false)
    const destPath = await window.setPronto.pickMusicXmlDestination(song.title, t('leadsheet.save_title'))
    if (destPath) await request(destPath, false)
  }

  const open = async () => {
    if (ls.path) setOpenFailed(!(await window.setPronto.openMusicXml(ls.path)))
  }

  return (
    <section className="card" aria-labelledby="leadsheet-title">
      <h3 id="leadsheet-title">{t('leadsheet.title')}</h3>
      <p>{t('leadsheet.intro')}</p>
      <p className="muted small">{t('leadsheet.follows_settings')}</p>

      {busy && (
        <div className="busy">
          <p>
            {ls.waiting_for_model
              ? t('leadsheet.downloading_model')
              : ls.status === 'queued'
                ? t('leadsheet.queued')
                : t('leadsheet.running')}
          </p>
          <ProgressBar value={ls.status === 'running' ? (ls.progress ?? 0) : null} label={t('leadsheet.running')} />
          <div className="row row-between">
            {ls.status === 'running' ? <Eta seconds={ls.eta_s} /> : <span />}
            <button className="btn btn-small" onClick={() => ls.job_id && cancel.mutate(ls.job_id)}>
              {t('common.cancel')}
            </button>
          </div>
          <p className="muted small">{t('leadsheet.keep_working')}</p>
        </div>
      )}

      {ls.status === 'done' && ls.path && (
        <div>
          <p className="ok">
            ✓ {t('leadsheet.done', { bars: ls.bars ?? 0, key: ls.key ?? '', time: ls.time_signature ?? '4/4' })}
          </p>
          <p className="muted small path">{ls.path}</p>
          <div className="row">
            <button className="btn btn-primary" onClick={() => void open()}>
              {t('leadsheet.open')}
            </button>
            <button className="btn" onClick={() => void window.setPronto.showInFolder(ls.path ?? '')}>
              {t('leadsheet.show')}
            </button>
          </div>
          <p className="muted small">{t('leadsheet.draft')}</p>
          {openFailed && (
            <p className="warning small" role="alert">
              {t('leadsheet.open_failed')}
            </p>
          )}
        </div>
      )}

      {ls.status === 'failed' && (
        <div className="error-box" role="alert">
          <p>{t(`errors.${ls.error_code}`, { defaultValue: t('errors.leadsheet_failed') })}</p>
        </div>
      )}

      {!busy && (
        <details className="advanced">
          <summary>{t('common.advanced')}</summary>
          <label className="row-inline">
            <span>{t('leadsheet.time_signature')}</span>
            <select value={timeSignature} onChange={(e) => setTimeSignature(e.target.value as TimeSignature)}>
              {TIME_SIGNATURES.map((ts) => (
                <option key={ts} value={ts}>
                  {ts === 'auto' ? t('leadsheet.time_auto') : ts}
                </option>
              ))}
            </select>
          </label>
          <p className="muted small">{t('leadsheet.time_hint')}</p>
        </details>
      )}

      {!busy && (
        <button
          className={`btn ${ls.status === 'done' ? '' : 'btn-primary btn-big'}`}
          onClick={() => void start()}
          disabled={create.isPending}
        >
          {ls.status === 'done' ? t('leadsheet.again') : t('leadsheet.start')}
        </button>
      )}

      <p className="muted small">{t('leadsheet.musescore_hint')}</p>

      {create.error && errorCode(create.error) !== 'model_not_installed' ? (
        <p className="warning small" role="alert">
          {t(`errors.${errorCode(create.error)}`, { defaultValue: t('errors.internal_error') })}
        </p>
      ) : null}

      <ConfirmDialog
        open={consent !== null}
        title={t('leadsheet.consent_title')}
        confirmLabel={t('leadsheet.consent_confirm', { size: formatBytes(consent?.bytes ?? 0, i18n.language) })}
        onConfirm={() => consent && void request(consent.destPath, true)}
        onCancel={() => setConsent(null)}
      >
        <p>{t('leadsheet.consent_body', { size: formatBytes(consent?.bytes ?? 0, i18n.language) })}</p>
        <p className="muted small">{t('separation.consent_once')}</p>
      </ConfirmDialog>
    </section>
  )
}
