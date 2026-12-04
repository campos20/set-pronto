import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { errorCode } from '../../api/client'
import { setlistsApi, SETLIST_KEYS, useApiMutation, useJobs } from '../../api/hooks'
import { ProgressBar } from '../../components/Progress'

const FORMATS = ['wav24', 'wav16', 'wav48', 'mp3'] as const

const STEM_NAMES = ['vocals', 'drums', 'bass', 'other'] as const

type Props = { open: boolean; setlistId: string; hasStems: boolean; onClose: () => void }

export function ExportDialog({ open, setlistId, hasStems, onClose }: Props) {
  const { t } = useTranslation()
  const ref = useRef<HTMLDialogElement>(null)
  const [format, setFormat] = useState<(typeof FORMATS)[number]>('wav24')
  const [folder, setFolder] = useState<string | null>(null)
  const [stems, setStems] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const exporter = useApiMutation(setlistsApi.exportTo, SETLIST_KEYS)
  const jobs = useJobs()
  const job = jobs.data?.find((j) => j.id === jobId)

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) {
      setJobId(null)
      exporter.reset()
      d.showModal()
    }
    if (!open && d.open) d.close()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const start = () => {
    if (!folder) return
    // Stem files are named in the user's language.
    const stemLabels = Object.fromEntries(STEM_NAMES.map((n) => [n, t(`stems.${n}`)]))
    exporter.mutate(
      { id: setlistId, destDir: folder, format, stems: hasStems && stems, stemLabels },
      { onSuccess: (r) => setJobId(r.job_id) }
    )
  }
  const doneFolder = job?.status === 'done' ? String(job.result?.folder ?? '') : null

  return (
    <dialog ref={ref} className="dialog" onCancel={(e) => (e.preventDefault(), onClose())}>
      <h2>{t('export.title')}</h2>
      <div className="dialog-body">
        <label className="row-inline">
          <span>{t('export.format')}</span>
          <select value={format} onChange={(e) => setFormat(e.target.value as (typeof FORMATS)[number])} disabled={!!jobId}>
            {FORMATS.map((f) => (
              <option key={f} value={f}>
                {t(`export.format_${f}`)}
              </option>
            ))}
          </select>
        </label>
        <div className="row-inline">
          <button className="btn" onClick={async () => setFolder(await window.setPronto.pickFolder())} disabled={!!jobId}>
            {t('export.choose_folder')}
          </button>
          <span className="muted small path">{folder ?? t('export.no_folder')}</span>
        </div>
        <p className="muted small">{t('export.hint')}</p>
        {hasStems && (
          <label className="row-inline">
            <input type="checkbox" checked={stems} onChange={(e) => setStems(e.target.checked)} disabled={!!jobId} />
            <span>
              {t('export.stems')}
              <span className="muted small block">{t('export.stems_hint')}</span>
            </span>
          </label>
        )}
        {job && job.status !== 'done' && job.status !== 'failed' && <ProgressBar value={job.status === 'running' ? job.progress : null} label={t('export.exporting')} />}
        {doneFolder && <p className="ok">✓ {t('export.done')}</p>}
        {(job?.status === 'failed' || exporter.error) && (
          <p className="warning" role="alert">
            {t(`errors.${job?.error_code ?? errorCode(exporter.error)}`, { defaultValue: t('errors.internal_error') })}
          </p>
        )}
      </div>
      <div className="row row-end">
        {doneFolder ? (
          <>
            <button className="btn" onClick={() => void window.setPronto.showInFolder(doneFolder)}>
              {t('export.open_folder')}
            </button>
            <button className="btn btn-primary" onClick={onClose}>
              {t('common.close')}
            </button>
          </>
        ) : (
          <>
            <button className="btn" onClick={onClose}>
              {t('common.cancel')}
            </button>
            <button className="btn btn-primary" onClick={start} disabled={!folder || !!jobId || exporter.isPending}>
              {t('export.start')}
            </button>
          </>
        )}
      </div>
    </dialog>
  )
}
