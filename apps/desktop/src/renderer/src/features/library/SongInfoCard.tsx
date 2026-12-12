import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { errorCode, type Song } from '../../api/client'
import { keys, songsApi, useApiMutation, useSongInfo } from '../../api/hooks'
import { formatDuration } from '../../lib/format'
import { keyChords, keyName, relativeKey, transposeKey, type Key } from '../../lib/music'

/** Smaller differences from standard tuning are not worth retuning an instrument for. */
const IN_TUNE_CENTS = 10
const ALL_KEYS: Key[] = (['major', 'minor'] as const).flatMap((mode) => Array.from({ length: 12 }, (_, tonic) => ({ tonic, mode })))
const keyId = (k: Key) => `${k.tonic}:${k.mode}`

/** Facts that help to play the song: key, chords that fit it, tempo, tuning; and where it came from. */
export function SongInfoCard({ song }: { song: Song }) {
  const { t, i18n } = useTranslation()
  const query = useSongInfo(song.id)
  const update = useApiMutation(songsApi.update, [keys.songs, ['info']])
  const [correcting, setCorrecting] = useState(false)
  const info = query.data
  if (query.error) return <p className="warning">{t(`errors.${errorCode(query.error)}`, { defaultValue: t('errors.internal_error') })}</p>
  if (!info) return <div className="spinner" aria-label={t('common.loading')} />

  const key = info.key ?? null
  const inShow = key && transposeKey(key, song.pitch_semitones)
  const changed = Math.round(song.pitch_semitones) !== 0 || song.tempo_ratio !== 1 || song.edits.segments.length > 0
  const unknown = <span className="muted">{t(info.status === 'pending' ? 'info.finding' : 'info.unknown')}</span>
  const withKey = (k: Key | null, show: (k: Key) => ReactNode) => (k ? show(k) : unknown)
  const name = (k: Key) => (
    <>
      <strong className="info-key">{keyName(k)}</strong> <span className="muted">{t(`info.${k.mode}`)}</span>
    </>
  )
  const saveKey = (k: Key | null) => {
    setCorrecting(false)
    update.mutate({ id: song.id, fields: { key: k } })
  }
  const detected = info.detected_key ?? null
  const originalKey = correcting ? (
    <select
      autoFocus
      aria-label={t('info.choose_key')}
      value={key ? keyId(key) : ''}
      onChange={(e) => saveKey(ALL_KEYS.find((k) => keyId(k) === e.target.value) ?? null)}
      onBlur={() => setCorrecting(false)}
      onKeyDown={(e) => e.key === 'Escape' && setCorrecting(false)}
    >
      {!key && <option value="">{t('info.choose_key')}</option>}
      {(['major', 'minor'] as const).map((mode) => (
        <optgroup key={mode} label={t(`info.${mode}`)}>
          {ALL_KEYS.filter((k) => k.mode === mode).map((k) => (
            <option key={keyId(k)} value={keyId(k)}>
              {keyName(k)}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  ) : (
    <>
      {withKey(key, name)}{' '}
      <button className="link-btn small" onClick={() => setCorrecting(true)} disabled={update.isPending} title={t('info.correct_hint')}>
        {t('info.correct')}
      </button>
    </>
  )
  const bpm = (ratio: number) => (song.bpm ? t('pitch.bpm', { bpm: Math.round(song.bpm * ratio) }) : unknown)

  const rows: [string, ReactNode, ReactNode][] = [
    [t('pitch.key'), originalKey, withKey(inShow, name)],
    [t('info.relative'), withKey(key, (k) => keyName(relativeKey(k))), withKey(inShow, (k) => keyName(relativeKey(k)))],
    [t('info.chords'), withKey(key, (k) => keyChords(k).join('  ')), withKey(inShow, (k) => keyChords(k).join('  '))],
    [t('pitch.tempo'), bpm(1), bpm(song.tempo_ratio)],
    [t('info.duration'), formatDuration(song.duration_s), formatDuration(song.output_duration_s)]
  ]

  const cents = info.tuning_cents ?? null
  const tuning =
    cents === null
      ? unknown
      : Math.abs(cents) < IN_TUNE_CENTS
        ? t('info.tuning_standard')
        : t(cents > 0 ? 'info.tuning_sharp' : 'info.tuning_flat', { cents: Math.abs(cents), hz: Math.round(440 * 2 ** (cents / 1200)) })
  const channels = info.channels === 1 ? t('info.mono') : info.channels === 2 ? t('info.stereo') : null
  const khz = info.sample_rate ? `${(info.sample_rate / 1000).toLocaleString(i18n.language)} kHz` : null

  return (
    <section className="card info-card" aria-labelledby="info-title">
      <h3 id="info-title">{t('info.title')}</h3>
      <table className="info-table">
        <thead className={changed ? '' : 'sr-only'}>
          <tr>
            <td />
            <th scope="col">{t('info.original')}</th>
            {changed && <th scope="col">{t('info.in_show')}</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, original, show]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>{original}</td>
              {changed && <td>{show}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {info.key_corrected ? (
        <p className="muted small">
          {t('info.corrected')}{' '}
          <button className="link-btn" onClick={() => saveKey(null)} disabled={update.isPending}>
            {detected ? t('info.use_detected_key', { key: keyName(detected) }) : t('info.use_detected')}
          </button>
        </p>
      ) : (
        <p className="muted small">{t('info.estimate')}</p>
      )}
      {update.error && (
        <p className="warning small" role="alert">
          {t(`errors.${errorCode(update.error)}`, { defaultValue: t('errors.internal_error') })}
        </p>
      )}

      <dl className="checks">
        <dt>{t('info.tuning')}</dt>
        <dd>{tuning}</dd>
        {song.leadsheet.time_signature && (
          <>
            <dt>{t('leadsheet.time_signature')}</dt>
            <dd>{song.leadsheet.time_signature}</dd>
          </>
        )}
        <dt>{t('info.setlists')}</dt>
        <dd>{info.setlists.length ? info.setlists.join(', ') : <span className="muted">{t('info.no_setlists')}</span>}</dd>
        <dt>{t('info.added')}</dt>
        <dd>{new Date(info.added_at).toLocaleDateString(i18n.language, { dateStyle: 'long' })}</dd>
        {info.origin_url && (
          <>
            <dt>{t('info.source')}</dt>
            <dd>
              <a className="link" href={info.origin_url} target="_blank" rel="noreferrer">
                {t('info.youtube')}
              </a>
            </dd>
          </>
        )}
        <dt>{t('info.file')}</dt>
        <dd>
          {song.original_filename} <span className="muted small">{[info.format, khz, channels].filter(Boolean).join(' · ')}</span>
        </dd>
      </dl>
    </section>
  )
}
