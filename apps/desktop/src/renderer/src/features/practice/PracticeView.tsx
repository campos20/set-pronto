import { useQuery } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, apiGet, errorCode, mediaUrl, type PracticeSettings, type Song } from '../../api/client'
import { songsApi, useApiMutation, useConnection, useSongInfo } from '../../api/hooks'
import { Eta, ProgressBar } from '../../components/Progress'
import { formatDuration } from '../../lib/format'
import { keyName, transposeKey } from '../../lib/music'
import { snap } from '../editor/editlist'
import { fitView, zoomView, type Peaks, type View } from '../editor/Timeline'
import { PracticeEngine } from './engine'
import { markEnd, markStart, type Loop } from './loop'
import { PracticeTimeline } from './PracticeTimeline'

type Beats = { status: 'ready' | 'pending'; bpm: number | null; beats: number[] }

const PITCH_LIMIT = 6 // reaches every key
const SPEED_MIN = 50
const SPEED_MAX = 120
const SPEED_STEP = 5
const SPEED_PRESETS = [50, 75, 100]
const SAVE_DELAY_MS = 500
const SKIP_S = 5
const SNAP_PX = 8
/** A and B are pressed by ear: they reach for a beat further away than a drag does. */
const SNAP_MARK_S = 0.25
/** Longer loops wait for the whole song (the API renders excerpts of up to 60 s). */
const EXCERPT_MAX_S = 58
const EXCERPT_PAD_S = 0.5

const settingsKey = (pitch: number, speed: number) => `${pitch}:${speed}`
const ORIGINAL = settingsKey(0, 100)

function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el && (['TEXTAREA', 'SELECT'].includes(el.tagName) || (el instanceof HTMLInputElement && el.type !== 'range'))
}

/**
 * Learn a song by ear: the original recording in a DAW-like window, with its own key and speed and a
 * part on repeat. Nothing has to be prepared and nothing here changes how the song plays in the show.
 */
export function PracticeView({ song, onExit }: { song: Song; onExit: () => void }) {
  const { t } = useTranslation()
  const conn = useConnection()
  const duration = song.duration_s ?? 0
  const engine = useRef<PracticeEngine | null>(null)
  const [pitch, setPitch] = useState(Math.round(song.practice.pitch_semitones))
  const [speed, setSpeed] = useState(Math.round(song.practice.tempo_ratio * 100))
  const [loop, setLoop] = useState<Loop | null>(() => {
    const l = song.practice.loop
    return l ? { start: l.start_s, end: l.end_s } : null
  })
  const [loopOn, setLoopOn] = useState(loop !== null)
  const [pending, setPending] = useState<number | null>(null)
  const [snapOn, setSnapOn] = useState(true)
  const [volume, setVolume] = useState(100)
  const [playhead, setPlayhead] = useState(0)
  const [view, setView] = useState<View>({ start: 0, pxPerSec: 10 })
  const [width, setWidth] = useState(0)
  const [loadError, setLoadError] = useState(false)
  const [fullKey, setFullKey] = useState<string | null>(null)
  const [, rerender] = useReducer((n: number) => n + 1, 0)

  const wanted = settingsKey(pitch, speed)
  const playing = engine.current?.playing ?? false
  const heard = engine.current?.heard ?? null

  const peaks = useQuery({
    queryKey: ['peaks', song.id, 'original'],
    queryFn: () => apiGet<Peaks>(conn, `/songs/${song.id}/peaks?stem=original`),
    staleTime: Infinity
  })
  const beats = useQuery({
    queryKey: ['beats', song.id],
    queryFn: () => apiGet<Beats>(conn, `/songs/${song.id}/beats`),
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 3000 : false)
  })
  const grid = useMemo(() => (beats.data?.status === 'ready' ? beats.data.beats : []), [beats.data])
  const bpm = beats.data?.bpm ? Math.round((beats.data.bpm * speed) / 100) : null

  // ---- audio ----
  const sync = () => {
    if (engine.current) setPlayhead(engine.current.position)
    rerender()
  }
  useEffect(() => {
    const e = new PracticeEngine(duration)
    engine.current = e
    e.onEnded = sync
    e.setWanted(wanted)
    e.setLoop(loopOn ? loop : null)
    sync()
    return () => {
      e.dispose()
      engine.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [song.id, duration])

  useEffect(() => {
    engine.current?.setWanted(wanted)
    rerender()
  }, [wanted])
  useEffect(() => engine.current?.setVolume(volume / 100), [volume])

  // The whole song at the saved settings, as soon as it is rendered.
  const saved = settingsKey(Math.round(song.practice.pitch_semitones), Math.round(song.practice.tempo_ratio * 100))
  const { status, progress, eta_s } = song.practice.audio
  const readyKey = status === 'ready' ? saved : null
  useEffect(() => {
    const e = engine.current
    if (!e || !readyKey) return
    const abort = new AbortController()
    const tempo = song.practice.tempo_ratio
    setLoadError(false)
    e.decode(mediaUrl(conn, `/songs/${song.id}/audio?stem=practice&k=${encodeURIComponent(readyKey)}`), abort.signal)
      .then((buffer) => {
        e.setFull({ key: readyKey, tempo, start: 0, buffer })
        setFullKey(readyKey)
      })
      .catch(() => {
        if (!abort.signal.aborted) setLoadError(true)
      })
    return () => abort.abort()
    // The tempo is part of readyKey.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conn, song.id, readyKey])

  // The whole song takes a while to render, the part on repeat only a few seconds: get that first.
  useEffect(() => {
    if (!loopOn || !loop || wanted === fullKey || wanted === ORIGINAL || loop.end - loop.start > EXCERPT_MAX_S) return
    const abort = new AbortController()
    const timer = window.setTimeout(() => {
      const e = engine.current
      if (!e) return
      const start = Number(Math.max(0, Math.min(loop.start - EXCERPT_PAD_S, duration - 3)).toFixed(2))
      const length = (loop.end - start + EXCERPT_PAD_S).toFixed(2)
      const path = `/songs/${song.id}/preview?original=true&start_s=${start}&duration_s=${length}&pitch=${pitch}&tempo=${speed / 100}`
      e.decode(mediaUrl(conn, path), abort.signal)
        .then((buffer) => {
          e.setExcerpt({ key: wanted, tempo: speed / 100, start, buffer })
          rerender()
        })
        .catch(() => {
          // The render of the whole song is on its way and reports its own errors.
        })
    }, SAVE_DELAY_MS)
    return () => {
      window.clearTimeout(timer)
      abort.abort()
    }
  }, [conn, song.id, duration, wanted, pitch, speed, loop, loopOn, fullKey])

  // ---- saving and rendering ----
  const update = useApiMutation(songsApi.update)
  const render = useApiMutation((c, id: string) => api(c, 'POST', `/songs/${id}/render`, { target: 'practice' }))
  const unsaved = useRef<PracticeSettings | null>(null)
  const flush = useRef(() => {})
  flush.current = () => {
    if (unsaved.current) update.mutate({ id: song.id, fields: { practice: unsaved.current } })
    unsaved.current = null
  }
  const opened = useRef({ pitch, speed, loop })
  useEffect(() => {
    const o = opened.current
    if (o.pitch === pitch && o.speed === speed && o.loop === loop) return // nothing changed yet
    opened.current = { pitch, speed, loop }
    unsaved.current = { pitch_semitones: pitch, tempo_ratio: speed / 100, loop: loop && { start_s: loop.start, end_s: loop.end } }
    const timer = window.setTimeout(() => flush.current(), SAVE_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [pitch, speed, loop])
  useEffect(() => () => flush.current(), [])

  // Render the new settings once each; if that was cancelled in the tasks panel, wait for a click.
  const requested = useRef('')
  const seenActive = useRef('')
  const settled = saved === wanted
  useEffect(() => {
    if (!settled) return
    if (status === 'queued' || status === 'running') seenActive.current = saved
    if (status === 'none' && requested.current !== saved) {
      requested.current = saved
      render.mutate(song.id)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled, saved, status, song.id])
  const stopped = settled && (status === 'failed' || render.isError || (status === 'none' && seenActive.current === saved && !render.isPending))
  const failure = update.error ?? render.error

  // ---- view ----
  const fitted = useRef(false)
  useEffect(() => {
    if (!width || !duration || fitted.current) return
    fitted.current = true
    setView(fitView(duration, width))
  }, [width, duration])
  useEffect(() => {
    if (!playing) return
    let raf = requestAnimationFrame(function tick() {
      const at = engine.current?.position ?? 0
      setPlayhead(at)
      setView((v) => {
        const visible = width / v.pxPerSec
        return at > v.start + visible * 0.95 || at < v.start ? { ...v, start: Math.max(0, Math.min(at - visible * 0.1, duration - visible)) } : v
      })
      raf = requestAnimationFrame(tick)
    })
    return () => cancelAnimationFrame(raf)
  }, [playing, width, duration])

  // ---- actions ----
  const snapTo = useCallback((time: number, tolerance: number) => (snapOn ? snap(time, grid, tolerance) : time), [snapOn, grid])
  const applyLoop = (next: Loop | null, on: boolean) => {
    setLoop(next)
    setLoopOn(on && next !== null)
    setPending(null)
    engine.current?.setLoop(on ? next : null)
    sync()
  }
  const toggle = () => {
    const e = engine.current
    if (!e) return
    if (e.playing) e.pause()
    else e.play()
    sync()
  }
  const seek = (time: number) => {
    engine.current?.seek(time)
    sync()
  }
  const here = () => snapTo(engine.current?.position ?? 0, SNAP_MARK_S)
  const markA = () => {
    const at = here()
    const r = markStart(loop, at)
    if (r.pending === null) applyLoop(r.loop, true)
    else {
      applyLoop(loop, false) // play on, past the previous loop, until B
      setPending(r.pending)
    }
  }
  const markB = () => {
    const next = markEnd(loop, pending, here())
    if (next) applyLoop(next, true)
  }
  const changeSpeed = (by: number) => setSpeed((s) => Math.max(SPEED_MIN, Math.min(SPEED_MAX, s + by)))
  const changePitch = (by: number) => setPitch((p) => Math.max(-PITCH_LIMIT, Math.min(PITCH_LIMIT, p + by)))

  const onKey = useRef((_: KeyboardEvent) => {})
  onKey.current = (e) => {
    if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey || document.querySelector('dialog[open]')) return
    const onSlider = e.target instanceof HTMLInputElement
    const actions: Record<string, (() => void) | false> = {
      ' ': !e.repeat && toggle,
      Home: !onSlider && (() => seek(engine.current?.home ?? 0)),
      ArrowLeft: !onSlider && (() => seek((engine.current?.position ?? 0) - SKIP_S)),
      ArrowRight: !onSlider && (() => seek((engine.current?.position ?? 0) + SKIP_S)),
      l: !e.repeat && (() => applyLoop(loop, !loopOn)),
      a: !e.repeat && markA,
      b: !e.repeat && markB
    }
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key
    const action = actions[key]
    if (key === ' ') e.preventDefault() // never also press the focused button
    if (!action) return
    e.preventDefault()
    action()
  }
  useEffect(() => {
    const listener = (e: KeyboardEvent) => onKey.current(e)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [])

  const songKey = useSongInfo(song.id).data?.key
  const pitchText = pitch > 0 ? `+${pitch}` : pitch < 0 ? `−${-pitch}` : '0'
  const heardSpeed = heard?.split(':')[1]

  return (
    <div className="practice" role="region" aria-label={t('practice.open')} data-position={playhead.toFixed(2)} data-heard={heard ?? ''}>
      <header className="practice-header">
        <button className="btn btn-small" onClick={onExit}>
          ← {t('practice.back')}
        </button>
        <div className="practice-title">
          <strong>{song.title}</strong>
          {song.artist && <span className="muted small">{song.artist}</span>}
        </div>
        <span className="muted small">{t('practice.separate_note')}</span>
      </header>

      <div className="transport" role="toolbar" aria-label={t('editor.transport')}>
        <button className="transport-btn" onClick={() => seek(engine.current?.home ?? 0)} aria-label={t('editor.to_start')} title={t('editor.to_start')}>
          ⏮
        </button>
        <button className="transport-btn transport-play" onClick={toggle} disabled={!heard} aria-label={playing ? t('player.pause') : t('player.play')}>
          {playing ? '❚❚' : '▶'}
        </button>
        <span className="lcd">
          <span>{formatDuration(playhead)}</span>
          <span className="lcd-dim"> / {formatDuration(duration)}</span>
          {bpm && <span className="lcd-dim lcd-bpm">{bpm} BPM</span>}
        </span>
        <div className="transport-group" role="group" aria-label={t('practice.loop')}>
          <button
            className={`transport-btn transport-text loop-btn${loopOn ? ' on' : ''}`}
            onClick={() => applyLoop(loop, !loopOn)}
            disabled={!loop}
            aria-pressed={loopOn}
            title={t('practice.loop_hint')}
          >
            ⟳ {t('practice.loop')}
          </button>
          <button className={`transport-btn transport-text${pending !== null ? ' on' : ''}`} onClick={markA} aria-label={t('practice.mark_a')} title={t('practice.mark_a')}>
            A
          </button>
          <button className="transport-btn transport-text" onClick={markB} aria-label={t('practice.mark_b')} title={t('practice.mark_b')}>
            B
          </button>
          <button className="transport-btn transport-text" onClick={() => applyLoop(null, false)} disabled={!loop && pending === null} aria-label={t('practice.loop_clear')} title={t('practice.loop_clear')}>
            ✕
          </button>
        </div>
        {loop && (
          <span className="loop-range">
            {formatDuration(loop.start)} – {formatDuration(loop.end)}
          </span>
        )}
        <div className="transport-group practice-zoom">
          {grid.length > 1 && (
            <button className={`transport-btn transport-text${snapOn ? ' on' : ''}`} onClick={() => setSnapOn((v) => !v)} aria-pressed={snapOn} title={t('practice.snap_hint')}>
              {t('editor.snap')}
            </button>
          )}
          <button className="transport-btn" onClick={() => setView(zoomView(view, 1 / 1.5, width, duration, playhead))} aria-label={t('editor.zoom_out')} title={t('editor.zoom_out')}>
            −
          </button>
          <button className="transport-btn" onClick={() => setView(zoomView(view, 1.5, width, duration, playhead))} aria-label={t('editor.zoom_in')} title={t('editor.zoom_in')}>
            +
          </button>
          <button className="transport-btn transport-text" onClick={() => setView(fitView(duration, width))}>
            {t('editor.zoom_fit')}
          </button>
        </div>
      </div>

      <div className="practice-arrange">
        <aside className="track-header">
          <strong>{t('practice.track')}</strong>
          <span className="muted tiny">{song.original_filename}</span>
          <label className="track-volume">
            <span className="small muted">{t('practice.volume')}</span>
            <input type="range" min={0} max={100} value={volume} onChange={(e) => setVolume(Number(e.target.value))} />
          </label>
        </aside>
        <PracticeTimeline
          duration={duration}
          peaks={peaks.data ?? null}
          loop={loop}
          loopOn={loopOn}
          pending={pending}
          playhead={playhead}
          grid={grid}
          view={view}
          onView={setView}
          snapTime={(time) => snapTo(time, SNAP_PX / view.pxPerSec)}
          onSeek={seek}
          onLoop={(next) => applyLoop(next, true)}
          onWidth={setWidth}
        />
      </div>

      <div className="practice-controls">
        <section className="practice-panel" aria-label={t('practice.speed')}>
          <label htmlFor="practice-speed">{t('practice.speed')}</label>
          <button className="transport-btn" onClick={() => changeSpeed(-SPEED_STEP)} disabled={speed <= SPEED_MIN} aria-label={t('practice.slower')} title={t('practice.slower')}>
            −
          </button>
          <input
            id="practice-speed"
            type="range"
            min={SPEED_MIN}
            max={SPEED_MAX}
            step={SPEED_STEP}
            value={speed}
            aria-valuetext={`${speed}%`}
            onChange={(e) => setSpeed(Number(e.target.value))}
          />
          <button className="transport-btn" onClick={() => changeSpeed(SPEED_STEP)} disabled={speed >= SPEED_MAX} aria-label={t('practice.faster')} title={t('practice.faster')}>
            +
          </button>
          <output className="lcd practice-value">{speed}%</output>
          <div className="transport-group">
            {SPEED_PRESETS.map((p) => (
              <button key={p} className={`transport-btn transport-text${speed === p ? ' on' : ''}`} onClick={() => setSpeed(p)} aria-pressed={speed === p}>
                {p}%
              </button>
            ))}
          </div>
        </section>
        <section className="practice-panel" aria-label={t('pitch.key')}>
          <span>{t('pitch.key')}</span>
          <button className="transport-btn" onClick={() => changePitch(-1)} disabled={pitch <= -PITCH_LIMIT} aria-label={t('pitch.down')} title={t('pitch.down')}>
            −
          </button>
          <output className="lcd practice-value">{pitchText}</output>
          <button className="transport-btn" onClick={() => changePitch(1)} disabled={pitch >= PITCH_LIMIT} aria-label={t('pitch.up')} title={t('pitch.up')}>
            +
          </button>
          <span className="muted small practice-key">
            {songKey && <strong className="sounding-key">{keyName(transposeKey(songKey, pitch))}</strong>}
            {pitch === 0 ? t('pitch.original') : pitch > 0 ? t('pitch.higher', { count: pitch }) : t('pitch.lower', { count: -pitch })}
          </span>
        </section>
      </div>

      <div className="practice-status" role="status">
        {loadError || failure || stopped ? (
          <p className="warning small">
            {loadError
              ? t('errors.audio_unreadable')
              : failure || status === 'failed'
                ? t(`errors.${failure ? errorCode(failure) : song.practice.audio.error_code}`, { defaultValue: t('errors.internal_error') })
                : t('practice.not_ready')}{' '}
            {stopped && (
              <button className="btn btn-small" onClick={() => render.mutate(song.id)}>
                {t('common.retry')}
              </button>
            )}
          </p>
        ) : fullKey !== wanted ? (
          <>
            <div className="practice-busy small">
              <span>
                {heard === wanted
                  ? t('practice.loop_ready')
                  : heard
                    ? t('practice.preparing_playing', { speed: heardSpeed })
                    : t('practice.preparing')}
              </span>
              {settled && status === 'running' && <Eta seconds={eta_s} />}
            </div>
            <ProgressBar value={settled && status === 'running' ? (progress ?? 0) : null} label={t('practice.preparing')} />
          </>
        ) : (
          <p className="muted small">{t('practice.help')}</p>
        )}
      </div>
    </div>
  )
}
