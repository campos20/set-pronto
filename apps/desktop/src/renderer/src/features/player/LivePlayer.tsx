import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { mediaUrl, type Setlist } from '../../api/client'
import { useConnection } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { formatDuration } from '../../lib/format'
import { initialState, needsConfirmation, reduce, type PlayerConfig, type PlayerEvent } from './machine'

type Props = { setlist: Setlist; onExit: () => void }
type Pending = { kind: 'event'; event: PlayerEvent } | { kind: 'exit' }

export function LivePlayer({ setlist, onExit }: Props) {
  const { t } = useTranslation()
  const conn = useConnection()
  const items = setlist.items
  const cfg: PlayerConfig = useMemo(
    () => ({
      between: items.map((i) => i.between_override ?? setlist.between_songs),
      gapSeconds: setlist.gap_s
    }),
    [items, setlist.between_songs, setlist.gap_s]
  )
  const [state, dispatchRaw] = useReducer((s: typeof initialState, e: PlayerEvent) => reduce(s, e, cfg), initialState)
  const [pending, setPending] = useState<Pending | null>(null)
  const [locked, setLocked] = useState(false)
  const [time, setTime] = useState({ current: 0, duration: 0 })
  const [now, setNow] = useState(Date.now())
  const [audioError, setAudioError] = useState(false)
  // Two elements: the one not playing has already loaded the next song (instant start).
  const slots = [useRef<HTMLAudioElement>(null), useRef<HTMLAudioElement>(null)]
  const current = slots[state.index % 2]
  const other = slots[(state.index + 1) % 2]
  const srcFor = (slot: number) => {
    const k = state.index % 2 === slot ? state.index : state.index + 1
    return k < items.length ? mediaUrl(conn, `/setlists/${setlist.id}/items/${items[k].id}/audio`) : undefined
  }

  // Keep the display awake while the player is open.
  useEffect(() => {
    void window.setPronto.setShowMode(true)
    return () => void window.setPronto.setShowMode(false)
  }, [])

  const dispatch = useCallback(
    (event: PlayerEvent) => {
      if (needsConfirmation(state, event.type)) setPending({ kind: 'event', event })
      else dispatchRaw(event)
    },
    [state]
  )
  const requestExit = () => {
    if (state.phase === 'playing' || state.phase === 'gap') setPending({ kind: 'exit' })
    else onExit()
  }

  // Drive the audio elements from the state.
  useEffect(() => {
    const el = current.current
    const prev = other.current
    if (!el) return
    if (prev && !prev.paused) prev.pause()
    if (state.phase === 'playing') {
      setAudioError(false)
      void el.play().catch(() => setAudioError(true))
    } else {
      el.pause()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.phase, state.index])
  // A newly cued song starts from the beginning; the other element gets ready for the one after.
  useEffect(() => {
    const el = current.current
    if (el && state.phase === 'ready') el.currentTime = 0
    const o = other.current
    if (o) {
      o.pause()
      o.currentTime = 0
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.index])

  // Gap countdown.
  useEffect(() => {
    if (state.phase !== 'gap' || state.gapEndsAt === null) return
    const id = window.setInterval(() => {
      setNow(Date.now())
      if (Date.now() >= (state.gapEndsAt ?? 0)) dispatchRaw({ type: 'gapDone' })
    }, 200)
    return () => window.clearInterval(id)
  }, [state.phase, state.gapEndsAt])

  // Keyboard: space, arrows, escape.
  const keys = useRef({ dispatch, requestExit, locked })
  keys.current = { dispatch, requestExit, locked }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector('dialog[open]')) return
      const k = keys.current
      if (e.code === 'Space') {
        e.preventDefault()
        k.dispatch({ type: 'toggle' })
      } else if (e.key === 'ArrowRight') {
        e.preventDefault()
        k.dispatch({ type: 'next' })
      } else if (e.key === 'ArrowLeft' && !k.locked) {
        e.preventDefault()
        k.dispatch({ type: 'prev' })
      } else if (e.key === 'Escape' && !k.locked) {
        e.preventDefault()
        k.requestExit()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const item = items[state.index]
  const next = items[state.index + 1]
  const total = time.duration || item?.duration_s || 0
  const played = Math.min(time.current, total)
  const gapLeft = state.gapEndsAt ? Math.max(0, Math.ceil((state.gapEndsAt - now) / 1000)) : 0
  const playing = state.phase === 'playing'

  return (
    <div className="live" role="region" aria-label={t('player.live_label')}>
      {[0, 1].map((slot) => (
        <audio
          key={slot}
          ref={slots[slot]}
          src={srcFor(slot)}
          preload="auto"
          onTimeUpdate={(e) => slot === state.index % 2 && setTime({ current: e.currentTarget.currentTime, duration: e.currentTarget.duration || 0 })}
          onLoadedMetadata={(e) => slot === state.index % 2 && setTime({ current: e.currentTarget.currentTime, duration: e.currentTarget.duration || 0 })}
          onEnded={() => slot === state.index % 2 && dispatchRaw({ type: 'ended', now: Date.now() })}
          onError={() => slot === state.index % 2 && setAudioError(true)}
        />
      ))}

      <header className="live-header">
        <span className="muted">{setlist.name}</span>
        <div className="row-inline">
          <button className={`btn btn-small ${locked ? 'btn-primary' : ''}`} onClick={() => setLocked((l) => !l)} aria-pressed={locked}>
            {locked ? `🔒 ${t('player.locked')}` : `🔓 ${t('player.lock')}`}
          </button>
          <button className="btn btn-small" onClick={requestExit} disabled={locked}>
            ✕ {t('player.exit')}
          </button>
        </div>
      </header>

      <main className="live-main">
        <p className="live-position muted">{t('player.position', { n: state.index + 1, count: items.length })}</p>
        <h1 className="live-title">{item?.song.title}</h1>
        {item?.song.artist && <p className="live-artist muted">{item.song.artist}</p>}

        {state.phase === 'finished' ? (
          <p className="live-big ok">{t('player.finished')}</p>
        ) : state.phase === 'gap' ? (
          <div className="live-gap">
            <p className="live-big">{t('player.next_in', { count: gapLeft })}</p>
            <div className="row">
              <button className="btn btn-primary" onClick={() => dispatchRaw({ type: 'skipGap' })}>
                ▶ {t('player.play_now')}
              </button>
              <button className="btn" onClick={() => dispatchRaw({ type: 'holdGap' })}>
                ❚❚ {t('player.wait')}
              </button>
            </div>
          </div>
        ) : (
          <>
            <p className="live-big" aria-live="off" aria-label={t('player.time_label', { played: formatDuration(played), total: formatDuration(total) })}>
              {formatDuration(played)}
              <span className="live-total"> / {formatDuration(total)}</span>
            </p>
            <div className="live-progress" aria-hidden="true">
              <div style={{ width: `${time.duration ? (time.current / time.duration) * 100 : 0}%` }} />
            </div>
          </>
        )}
        {audioError && <p className="warning">{t('player.audio_error')}</p>}

        <div className="live-controls">
          <button className="btn live-btn" onClick={() => dispatch({ type: 'prev' })} disabled={locked || (state.index === 0 && state.phase !== 'finished')} aria-label={t('player.previous')}>
            ⏮
          </button>
          <button
            className="btn btn-primary live-btn live-play"
            onClick={() => dispatch({ type: 'toggle' })}
            disabled={state.phase === 'finished'}
            aria-label={playing ? t('player.pause') : t('player.play')}
          >
            {playing ? '❚❚' : '▶'}
          </button>
          <button className="btn live-btn" onClick={() => dispatch({ type: 'next' })} disabled={!next && state.phase !== 'gap'} aria-label={t('player.next')}>
            ⏭
          </button>
        </div>
        <p className="muted small">{t('player.keys')}</p>
      </main>

      <aside className="live-next">
        {next ? (
          <>
            <span className="muted small">{t('player.up_next')}</span>
            <strong>{next.song.title}</strong>
            <span className="muted small">
              {cfg.between[state.index] === 'auto' ? t('player.then_auto', { count: setlist.gap_s }) : t('player.then_stop')}
            </span>
          </>
        ) : (
          <span className="muted small">{t('player.last_song')}</span>
        )}
      </aside>

      <ol className="live-list">
        {items.map((it, i) => (
          <li key={it.id} className={i === state.index ? 'current' : i < state.index ? 'done' : ''}>
            <button className="live-list-btn" disabled={locked} onClick={() => dispatch({ type: 'jump', index: i })}>
              <span>{i + 1}. {it.song.title}</span>
              <span className="muted small">{formatDuration(it.duration_s)}</span>
            </button>
          </li>
        ))}
      </ol>

      <ConfirmDialog
        open={pending !== null}
        title={pending?.kind === 'exit' ? t('player.confirm_exit_title') : t('player.confirm_skip_title')}
        confirmLabel={pending?.kind === 'exit' ? t('player.confirm_exit') : t('player.confirm_skip')}
        danger
        onConfirm={() => {
          const p = pending
          setPending(null)
          if (p?.kind === 'exit') onExit()
          else if (p?.kind === 'event') dispatchRaw(p.event)
        }}
        onCancel={() => setPending(null)}
      >
        <p>{t('player.confirm_body')}</p>
      </ConfirmDialog>
    </div>
  )
}
