import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { mediaUrl, type Setlist, type SetlistItem } from '../../api/client'
import { useConnection } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { formatDuration } from '../../lib/format'
import { MediaDeck, StemDeck, type Deck } from './decks'
import { initialState, needsConfirmation, reduce, type PlayerConfig, type PlayerEvent } from './machine'
import { isChanged, isMuted, levelsFor, MAX_VOLUME, reset, setLevel, toggleMute, volumesFor, type MixerState } from './mixer'

type Props = { setlist: Setlist; onExit: () => void }
type Pending = { kind: 'event'; event: PlayerEvent } | { kind: 'exit' }
type Slot = { itemId: string | null; deck: Deck | null }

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
  const [mixer, setMixer] = useState<MixerState>({})
  const mixerRef = useRef(mixer)
  mixerRef.current = mixer
  // Two decks: the one not playing has already loaded the next song (instant start).
  const slots = useRef<Slot[]>([
    { itemId: null, deck: null },
    { itemId: null, deck: null }
  ])
  const indexRef = useRef(state.index)
  indexRef.current = state.index
  const currentDeck = () => slots.current[indexRef.current % 2].deck

  const makeDeck = useCallback(
    (item: SetlistItem): Deck => {
      const url = `/setlists/${setlist.id}/items/${item.id}/audio`
      if (!item.stems.length) return new MediaDeck(mediaUrl(conn, url))
      const volumes = volumesFor(mixerRef.current, item.id, item.stems)
      return new StemDeck(item.stems.map((s) => ({ name: s.name, url: mediaUrl(conn, `${url}?stem=${s.name}`), volume: volumes[s.name] })))
    },
    [conn, setlist.id]
  )

  // Load the current song and the next one into the two decks (the slot follows the index parity).
  useEffect(() => {
    for (const slot of [0, 1]) {
      const k = state.index % 2 === slot ? state.index : state.index + 1
      const item = k < items.length ? items[k] : null
      const s = slots.current[slot]
      if (s.itemId === (item?.id ?? null)) continue
      s.deck?.dispose()
      s.itemId = item?.id ?? null
      s.deck = item ? makeDeck(item) : null
      const deck = s.deck
      if (deck) {
        deck.onEnded = () => deck === currentDeck() && dispatchRaw({ type: 'ended', now: Date.now() })
        deck.onError = () => deck === currentDeck() && setAudioError(true)
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.index, items, makeDeck])
  useEffect(
    () => () => {
      for (const s of slots.current) {
        s.deck?.dispose()
        s.deck = null
        s.itemId = null
      }
    },
    []
  )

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

  // Drive the decks from the state.
  useEffect(() => {
    const deck = slots.current[state.index % 2].deck
    slots.current[(state.index + 1) % 2].deck?.pause()
    if (!deck) return
    if (state.phase === 'playing') {
      setAudioError(false)
      deck.play()
    } else {
      deck.pause()
    }
  }, [state.phase, state.index])
  // A newly cued song starts from the beginning; the other deck gets ready for the one after.
  useEffect(() => {
    const deck = slots.current[state.index % 2].deck
    if (deck && state.phase === 'ready') deck.rewind()
    const o = slots.current[(state.index + 1) % 2].deck
    if (o) {
      o.pause()
      o.rewind()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.index])
  // Position for the clock and progress bar.
  useEffect(() => {
    const id = window.setInterval(() => {
      const deck = currentDeck()
      if (deck) setTime({ current: deck.currentTime, duration: deck.duration })
    }, 250)
    return () => window.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  // Live stem volumes follow the mixer (both decks: a change can be made for the song up next).
  useEffect(() => {
    for (const s of slots.current) {
      const item = items.find((i) => i.id === s.itemId)
      if (!s.deck || !item?.stems.length) continue
      const volumes = volumesFor(mixer, item.id, item.stems)
      for (const stem of item.stems) s.deck.setVolume(stem.name, volumes[stem.name])
    }
  }, [mixer, items, state.index])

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
    <div className="live" role="region" aria-label={t('player.live_label')} data-phase={state.phase} data-position={time.current.toFixed(2)}>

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
        {item && item.stems.length > 0 && state.phase !== 'finished' && (
          <LiveMixer item={item} mixer={mixer} locked={locked} onChange={setMixer} />
        )}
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

type MixerProps = { item: SetlistItem; mixer: MixerState; locked: boolean; onChange: (m: MixerState) => void }

/** Stem faders for the song on stage. Live only: the saved mix comes back next time. */
function LiveMixer({ item, mixer, locked, onChange }: MixerProps) {
  const { t } = useTranslation()
  const levels = levelsFor(mixer, item.id, item.stems)
  return (
    <section className="live-mixer" aria-label={t('mixer.live_title')}>
      <div className="row row-between">
        <strong>{t('mixer.live_title')}</strong>
        <button className="btn btn-small" disabled={locked || !isChanged(mixer, item.id, item.stems)} onClick={() => onChange(reset(mixer, item.id))}>
          {t('mixer.reset')}
        </button>
      </div>
      <div className="mixer-strips">
        {item.stems.map((s) => {
          const muted = isMuted(mixer, item.id, s.name)
          const label = t(`stems.${s.name}`)
          return (
            <div key={s.name} className={`mixer-strip ${muted ? 'muted-strip' : ''}`}>
              <span className="mixer-name">{label}</span>
              <input
                type="range"
                min={0}
                max={MAX_VOLUME * 100}
                step={5}
                value={Math.round(levels[s.name] * 100)}
                disabled={locked}
                aria-label={t('mixer.volume_of', { stem: label })}
                aria-valuetext={`${Math.round(levels[s.name] * 100)}%`}
                onChange={(e) => onChange(setLevel(mixer, item.id, item.stems, s.name, Number(e.target.value) / 100))}
              />
              <span className="mixer-value muted small">{Math.round(levels[s.name] * 100)}%</span>
              <button
                className={`btn btn-small ${muted ? 'btn-danger-soft' : ''}`}
                aria-pressed={muted}
                disabled={locked}
                onClick={() => onChange(toggleMute(mixer, item.id, item.stems, s.name))}
              >
                {muted ? t('mixer.unmute') : t('mixer.mute')}
              </button>
            </div>
          )
        })}
      </div>
      <p className="muted tiny">{t('mixer.live_hint')}</p>
    </section>
  )
}
