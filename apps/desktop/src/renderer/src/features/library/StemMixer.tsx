import { useEffect, useReducer, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { mediaUrl, type Song } from '../../api/client'
import { songsApi, useApiMutation, useConnection } from '../../api/hooks'
import { formatDuration } from '../../lib/format'
import { MultiTrack } from '../../lib/multitrack'
import { MAX_VOLUME } from '../player/mixer'

const SAVE_DELAY_MS = 500

/** Stems mode: listen to the separated parts together and set each one's volume for the show. */
export function StemMixer({ song }: { song: Song }) {
  const { t } = useTranslation()
  const conn = useConnection()
  const update = useApiMutation(songsApi.update)
  const stems = Object.keys(song.stem_volumes)
  const [levels, setLevels] = useState<Record<string, number>>(song.stem_volumes)
  const [solo, setSolo] = useState<string | null>(null)
  const [error, setError] = useState(false)
  const [pos, setPos] = useState({ time: 0, duration: 0 })
  const [, rerender] = useReducer((x: number) => x + 1, 0)
  const engine = useRef<MultiTrack | null>(null)
  const unmuteTo = useRef<Record<string, number>>({})
  const pending = useRef<Record<string, number>>({})
  const saveTimer = useRef<number | null>(null)

  // Only the song's own audible levels while listening; solo is for listening only (not saved).
  const audible = (name: string) => (solo ? (name === solo ? levels[name] || 1 : 0) : levels[name])

  const flush = () => {
    if (saveTimer.current !== null) window.clearTimeout(saveTimer.current)
    saveTimer.current = null
    if (Object.keys(pending.current).length) {
      update.mutate({ id: song.id, fields: { stem_volumes: pending.current } })
      pending.current = {}
    }
  }

  // Another song: start over (saving what was changed on the previous one).
  useEffect(() => {
    setLevels(song.stem_volumes)
    setSolo(null)
    setError(false)
    return () => {
      flush()
      engine.current?.dispose()
      engine.current = null
      setPos({ time: 0, duration: 0 })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [song.id])

  useEffect(() => {
    for (const name of stems) engine.current?.setVolume(name, audible(name))
  })

  useEffect(() => {
    const id = window.setInterval(() => {
      const e = engine.current
      if (e?.playing) setPos({ time: e.currentTime, duration: e.duration })
    }, 200)
    return () => window.clearInterval(id)
  }, [])

  const toggle = () => {
    if (!engine.current) {
      const e = new MultiTrack(
        stems.map((name) => ({ name, url: mediaUrl(conn, `/songs/${song.id}/audio?stem=${name}`), volume: audible(name) }))
      )
      e.onStateChange = () => {
        setPos({ time: e.currentTime, duration: e.duration })
        rerender()
      }
      e.onError = () => setError(true)
      engine.current = e
    }
    const e = engine.current
    if (e.playing) e.pause()
    else e.play()
  }

  const setLevel = (name: string, volume: number) => {
    setLevels((l) => ({ ...l, [name]: volume }))
    pending.current[name] = volume
    if (saveTimer.current !== null) window.clearTimeout(saveTimer.current)
    saveTimer.current = window.setTimeout(flush, SAVE_DELAY_MS)
  }
  const toggleMute = (name: string) => {
    if (levels[name] > 0) {
      unmuteTo.current[name] = levels[name]
      setLevel(name, 0)
    } else {
      setLevel(name, unmuteTo.current[name] ?? 1)
    }
  }

  const e = engine.current
  const playing = e?.playing ?? false
  const loading = playing && !e?.loaded

  return (
    <section className="card" aria-labelledby="mixer-title">
      <h3 id="mixer-title">{t('mixer.title')}</h3>
      <div className="player-controls">
        <button className="btn btn-primary btn-round" onClick={toggle} aria-label={playing ? t('player.pause') : t('player.play')}>
          {playing ? '❚❚' : '▶'}
        </button>
        <span className="time">{loading ? t('mixer.loading') : `${formatDuration(pos.time)} / ${formatDuration(pos.duration || song.duration_s)}`}</span>
        <input
          className="mixer-seek"
          type="range"
          min={0}
          max={pos.duration || 1}
          step={0.1}
          value={pos.time}
          disabled={!e?.loaded}
          aria-label={t('mixer.seek')}
          onChange={(ev) => {
            e?.seek(Number(ev.target.value))
            setPos((p) => ({ ...p, time: Number(ev.target.value) }))
          }}
        />
      </div>
      <div className="mixer-strips">
        {stems.map((name) => {
          const label = t(`stems.${name}`)
          const pct = Math.round((levels[name] ?? 1) * 100)
          return (
            <div key={name} className={`mixer-strip ${levels[name] === 0 ? 'muted-strip' : ''}`}>
              <span className="mixer-name">{label}</span>
              <input
                type="range"
                min={0}
                max={MAX_VOLUME * 100}
                step={5}
                value={pct}
                aria-label={t('mixer.volume_of', { stem: label })}
                aria-valuetext={`${pct}%`}
                onChange={(ev) => setLevel(name, Number(ev.target.value) / 100)}
              />
              <span className="mixer-value muted small">{pct}%</span>
              <button className={`btn btn-small ${levels[name] === 0 ? 'btn-danger-soft' : ''}`} aria-pressed={levels[name] === 0} onClick={() => toggleMute(name)}>
                {levels[name] === 0 ? t('mixer.unmute') : t('mixer.mute')}
              </button>
              <button
                className={`btn btn-small ${solo === name ? 'btn-primary' : ''}`}
                aria-pressed={solo === name}
                title={t('mixer.solo_hint')}
                onClick={() => setSolo((s) => (s === name ? null : name))}
              >
                {t('mixer.solo')}
              </button>
            </div>
          )
        })}
      </div>
      {error && (
        <p className="warning small" role="alert">
          {t('mixer.load_error')}
        </p>
      )}
      <p className="muted small">{t('mixer.hint')}</p>
    </section>
  )
}
