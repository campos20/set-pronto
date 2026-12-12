import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, errorCode, mediaUrl, type Song } from '../../api/client'
import { keys, songsApi, useApiMutation, useConnection, useSongInfo } from '../../api/hooks'
import { Eta, ProgressBar } from '../../components/Progress'
import { formatDuration } from '../../lib/format'
import { keyName, transposeKey } from '../../lib/music'

const PITCH_MIN = -6
const PITCH_MAX = 6
const TEMPO_MIN = 80
const TEMPO_MAX = 120
const PREVIEW_S = 20

/** Large changes degrade quality noticeably (docs/ARCHITECTURE.md). */
export function isLargeChange(pitch: number, tempoPct: number): boolean {
  return Math.abs(pitch) >= 4 || tempoPct < 85 || tempoPct > 115
}

export function PitchTempoCard({ song }: { song: Song }) {
  const { t } = useTranslation()
  const conn = useConnection()
  const qc = useQueryClient()
  const [pitch, setPitch] = useState(Math.round(song.pitch_semitones))
  const [tempo, setTempo] = useState(Math.round(song.tempo_ratio * 100))
  const [formants, setFormants] = useState(song.preserve_formants)
  const [previewStart, setPreviewStart] = useState(() => Math.min(30, Math.max(0, (song.duration_s ?? 0) / 3)))
  const [preview, setPreview] = useState<{ url: string; kind: 'changed' | 'original' } | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const audio = useRef<HTMLAudioElement>(null)

  useEffect(() => {
    setPitch(Math.round(song.pitch_semitones))
    setTempo(Math.round(song.tempo_ratio * 100))
    setFormants(song.preserve_formants)
  }, [song.id, song.pitch_semitones, song.tempo_ratio, song.preserve_formants])

  const update = useApiMutation(songsApi.update)
  const render = useApiMutation((c, id: string) => api(c, 'POST', `/songs/${id}/render`, { target: 'stretched' }))

  const applied = pitch === Math.round(song.pitch_semitones) && tempo === Math.round(song.tempo_ratio * 100) && formants === song.preserve_formants
  const blocked = song.stretched.status === 'blocked'
  const busy = song.stretched.status === 'queued' || song.stretched.status === 'running'
  const maxStart = Math.max(0, (song.duration_s ?? 0) - PREVIEW_S)

  const listen = (kind: 'changed' | 'original') => {
    const p = kind === 'changed' ? pitch : 0
    const tr = kind === 'changed' ? tempo / 100 : 1
    const path = `/songs/${song.id}/preview?start_s=${previewStart.toFixed(1)}&duration_s=${PREVIEW_S}&pitch=${p}&tempo=${tr}&formants=${formants}`
    setPreviewLoading(true)
    setPreview({ url: mediaUrl(conn, path), kind })
  }

  const applyChanges = async () => {
    await update.mutateAsync({ id: song.id, fields: { pitch_semitones: pitch, tempo_ratio: tempo / 100, preserve_formants: formants } })
    await render.mutateAsync(song.id)
    void qc.invalidateQueries({ queryKey: keys.songs })
  }

  const songKey = useSongInfo(song.id).data?.key
  const pitchLabel =
    pitch === 0 ? t('pitch.original') : pitch > 0 ? t('pitch.higher', { count: pitch }) : t('pitch.lower', { count: -pitch })
  const bpm = song.bpm ? Math.round(song.bpm * (tempo / 100)) : null

  return (
    <section className="card pitch-card" aria-labelledby="pt-title">
      <h3 id="pt-title">{t('pitch.title')}</h3>
      {blocked && <p className="muted">{t('pitch.blocked')}</p>}

      <div className="pt-row">
        <span className="pt-label">{t('pitch.key')}</span>
        <div className="stepper">
          <button className="btn" onClick={() => setPitch((v) => Math.max(PITCH_MIN, v - 1))} disabled={pitch <= PITCH_MIN || busy} aria-label={t('pitch.down')}>
            −
          </button>
          <output className="stepper-value" aria-live="polite">
            {pitch > 0 ? `+${pitch}` : pitch}
          </output>
          <button className="btn" onClick={() => setPitch((v) => Math.min(PITCH_MAX, v + 1))} disabled={pitch >= PITCH_MAX || busy} aria-label={t('pitch.up')}>
            +
          </button>
        </div>
        <span className="muted">
          {songKey && <strong className="sounding-key">{keyName(transposeKey(songKey, pitch))}</strong>}
          {pitchLabel}
        </span>
      </div>

      <div className="pt-row">
        <label className="pt-label" htmlFor="tempo">
          {t('pitch.tempo')}
        </label>
        <input
          id="tempo"
          type="range"
          min={TEMPO_MIN}
          max={TEMPO_MAX}
          step={1}
          value={tempo}
          disabled={busy}
          onChange={(e) => setTempo(Number(e.target.value))}
        />
        <span className="stepper-value">{tempo}%</span>
        <span className="muted">{bpm ? t('pitch.bpm', { bpm }) : tempo === 100 ? t('pitch.tempo_original') : ''}</span>
      </div>

      {isLargeChange(pitch, tempo) && <p className="warning small">{t('pitch.large_change')}</p>}

      <details className="advanced">
        <summary>{t('common.advanced')}</summary>
        <label className="row-inline">
          <input type="checkbox" checked={formants} onChange={(e) => setFormants(e.target.checked)} disabled={busy} />
          <span>
            {t('pitch.formants')}
            <span className="muted small block">{t('pitch.formants_hint')}</span>
          </span>
        </label>
      </details>

      <div className="preview">
        <label className="row-inline small" htmlFor="preview-start">
          {t('pitch.preview_from', { time: formatDuration(previewStart) })}
        </label>
        <input id="preview-start" type="range" min={0} max={maxStart} step={1} value={previewStart} onChange={(e) => setPreviewStart(Number(e.target.value))} />
        <div className="row">
          <button className="btn" onClick={() => listen('changed')} disabled={blocked}>
            ▶ {t('pitch.preview')}
          </button>
          <button className="btn" onClick={() => listen('original')} disabled={blocked}>
            ▶ {t('pitch.preview_original')}
          </button>
          {previewLoading && <span className="muted small">{t('pitch.preview_loading')}</span>}
        </div>
        {preview && (
          <audio
            ref={audio}
            key={preview.url}
            src={preview.url}
            autoPlay
            controls
            className="final-audio"
            onCanPlay={() => setPreviewLoading(false)}
            onError={() => setPreviewLoading(false)}
            aria-label={preview.kind === 'changed' ? t('pitch.preview') : t('pitch.preview_original')}
          />
        )}
      </div>

      <div className="row">
        <button className="btn btn-primary" onClick={() => void applyChanges()} disabled={applied || blocked || busy || update.isPending}>
          {t('pitch.apply')}
        </button>
        <button
          className="btn"
          onClick={() => {
            setPitch(0)
            setTempo(100)
          }}
          disabled={busy || (pitch === 0 && tempo === 100)}
        >
          {t('pitch.reset')}
        </button>
        {!applied && !busy && <span className="muted small">{t('pitch.not_applied')}</span>}
      </div>

      {busy && (
        <div className="busy">
          <p>{t('pitch.applying')}</p>
          <ProgressBar value={song.stretched.status === 'running' ? (song.stretched.progress ?? 0) : null} label={t('pitch.applying')} />
          <Eta seconds={song.stretched.eta_s} />
        </div>
      )}
      {song.stretched.status === 'failed' && (
        <p className="warning small">{t(`errors.${song.stretched.error_code}`, { defaultValue: t('errors.internal_error') })}</p>
      )}
      {(update.error || render.error) && (
        <p className="warning small" role="alert">
          {t(`errors.${errorCode(update.error ?? render.error)}`, { defaultValue: t('errors.internal_error') })}
        </p>
      )}
    </section>
  )
}
