import { useEffect, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Song } from '../../api/client'
import { useApiMutation } from '../../api/hooks'
import { Eta, ProgressBar } from '../../components/Progress'

type Props = { song: Song; onGoTo: (tab: 'vocals' | 'pitch') => void; children: ReactNode }

/** The editor works on the audio after vocal removal and pitch/tempo; explain what is missing. */
export function EditorGate({ song, onGoTo, children }: Props) {
  const { t } = useTranslation()
  const render = useApiMutation((c, id: string) => api(c, 'POST', `/songs/${id}/render`, { target: 'stretched' }))
  const s = song.stretched
  // Stems mode: when only the mix of already processed stems is missing, just make it.
  const autoStart = s.status === 'none' && s.quick
  useEffect(() => {
    if (autoStart && !render.isPending) render.mutate(song.id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoStart, song.id])

  if (s.status === 'ready') return <>{children}</>
  if (autoStart) {
    return (
      <div className="card">
        <p>{t('editor.mixing')}</p>
        <ProgressBar value={null} label={t('editor.mixing')} />
      </div>
    )
  }
  if (s.status === 'blocked') {
    return (
      <div className="card">
        <p>{t('editor.needs_vocals')}</p>
        <button className="btn btn-primary" onClick={() => onGoTo('vocals')}>
          {t('editor.go_vocals')}
        </button>
      </div>
    )
  }
  if (s.status === 'queued' || s.status === 'running') {
    return (
      <div className="card">
        <p>{t('pitch.applying')}</p>
        <ProgressBar value={s.status === 'running' ? (s.progress ?? 0) : null} label={t('pitch.applying')} />
        <Eta seconds={s.eta_s} />
      </div>
    )
  }
  return (
    <div className="card">
      <p>{s.status === 'failed' ? t(`errors.${s.error_code}`, { defaultValue: t('errors.internal_error') }) : t('editor.needs_apply')}</p>
      <div className="row">
        <button className="btn btn-primary" onClick={() => render.mutate(song.id)} disabled={render.isPending}>
          {t('editor.apply_now')}
        </button>
        <button className="btn" onClick={() => onGoTo('pitch')}>
          {t('editor.go_pitch')}
        </button>
      </div>
    </div>
  )
}
