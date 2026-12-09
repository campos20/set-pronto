import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, apiGet, errorCode, mediaUrl, type Song } from '../../api/client'
import { keys, songsApi, useApiMutation, useConnection } from '../../api/hooks'
import { Eta, ProgressBar } from '../../components/Progress'
import { formatDuration } from '../../lib/format'
import * as E from './editlist'
import { EditorEngine } from './engine'
import { historyReducer, initHistory } from './history'
import { Timeline, fitView, zoomView, type Peaks, type View } from './Timeline'

type Beats = { status: 'ready' | 'pending'; bpm: number | null; beats: number[] }

const SAVE_DELAY_MS = 600
const SNAP_TOLERANCE_PX = 8
const END_FADE_S = 2

function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el && (['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName) || el.isContentEditable)
}

export function Editor({ song }: { song: Song }) {
  const { t } = useTranslation()
  const conn = useConnection()
  const qc = useQueryClient()
  const engine = useRef<EditorEngine | null>(null)
  const [duration, setDuration] = useState(0)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [playhead, setPlayhead] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [loop, setLoop] = useState(false)
  const [snapOn, setSnapOn] = useState(true)
  const [selection, setSelection] = useState<[number, number] | null>(null)
  const [view, setView] = useState<View>({ start: 0, pxPerSec: 20 })
  const [timelineWidth, setTimelineWidth] = useState(0)
  const timelineWidthRef = useRef(0)
  timelineWidthRef.current = timelineWidth
  const needsFit = useRef(true)
  const [saving, setSaving] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const box = useRef<HTMLDivElement>(null)
  const tempo = song.tempo_ratio
  // The audio the editor works on changes when pitch/tempo/separation change: reload then.
  const audioKey = `${song.id}:${song.pitch_semitones}:${tempo}:${song.preserve_formants}:${song.separation_mode}:${song.quality}`

  const [history, dispatch] = useReducer(historyReducer<E.Seg[]>, initHistory<E.Seg[]>([]))
  const segs = history.present

  const peaks = useQuery({
    queryKey: ['peaks', song.id, 'edit_base', audioKey],
    queryFn: () => apiGet<Peaks>(conn, `/songs/${song.id}/peaks?stem=edit_base`),
    staleTime: Infinity
  })
  const beats = useQuery({
    queryKey: ['beats', song.id],
    queryFn: () => apiGet<Beats>(conn, `/songs/${song.id}/beats`),
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 3000 : false)
  })

  // Load audio (and the saved edit list) whenever the underlying audio changes.
  useEffect(() => {
    const eng = new EditorEngine()
    engine.current = eng
    eng.onEnded = () => setPlaying(false)
    setLoadError(null)
    setDuration(0)
    eng
      .load(mediaUrl(conn, `/songs/${song.id}/audio?stem=edit_base`))
      .then((d) => {
        setDuration(d)
        dispatch({ type: 'reset', value: E.fromApi(song.edits, tempo, d) })
        needsFit.current = true // fitted once the timeline knows its width
        setPlayhead(0)
      })
      .catch(() => setLoadError('audio_unreadable'))
    return () => eng.dispose()
    // Edits are loaded once per audio; later server echoes must not overwrite local edits.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [audioKey, conn])

  // Fit the whole song in view when it loads (needs the timeline's real width).
  useEffect(() => {
    if (duration > 0 && timelineWidth > 0 && needsFit.current) {
      needsFit.current = false
      setView(fitView(duration, timelineWidth))
    }
  }, [duration, timelineWidth])

  // Autosave (debounced) whenever the edit list changes.
  const lastSaved = useRef<string>('')
  const update = useApiMutation(songsApi.update)
  useEffect(() => {
    if (!duration || !segs.length) return
    const body = E.toApi(segs, tempo, duration)
    const text = JSON.stringify(body)
    if (!lastSaved.current) {
      lastSaved.current = text // initial load, nothing to save
      return
    }
    if (text === lastSaved.current) return
    setSaving('saving')
    const timer = window.setTimeout(() => {
      update.mutate(
        { id: song.id, fields: { edits: body } },
        {
          onSuccess: () => {
            lastSaved.current = text
            setSaving('saved')
          },
          onError: () => setSaving('error')
        }
      )
    }, SAVE_DELAY_MS)
    return () => window.clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [segs, duration, tempo, song.id])
  useEffect(() => {
    lastSaved.current = ''
  }, [audioKey])

  // Playhead animation while playing (and keep it in view).
  useEffect(() => {
    if (!playing) return
    let raf = 0
    const tick = () => {
      const pos = engine.current?.position()
      if (pos != null) {
        setPlayhead(pos)
        setView((v) => {
          const visible = (timelineWidthRef.current || 800) / v.pxPerSec
          return pos > v.start + visible * 0.9 || pos < v.start ? { ...v, start: Math.max(0, pos - visible * 0.1) } : v
        })
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing])

  // Loop: restart the selection when it ends.
  useEffect(() => {
    const eng = engine.current
    if (!eng) return
    eng.onEnded = () => {
      if (loop && selection) {
        eng.play(segs, selection[0], selection[1])
      } else {
        setPlaying(false)
      }
    }
  }, [loop, selection, segs])

  const grid = useMemo(() => {
    if (beats.data?.status === 'ready' && beats.data.beats.length > 1) {
      return beats.data.beats.map((b) => b / tempo)
    }
    return E.timeGrid(duration, view.pxPerSec > 60 ? 0.5 : 1)
  }, [beats.data, tempo, duration, view.pxPerSec])
  const hasBeats = beats.data?.status === 'ready' && (beats.data.beats.length ?? 0) > 1

  const snapTime = useCallback(
    (time: number) => (snapOn ? E.snap(time, grid, SNAP_TOLERANCE_PX / view.pxPerSec) : time),
    [snapOn, grid, view.pxPerSec]
  )

  // ---- actions ----
  const apply = (next: E.Seg[]) => {
    if (!next.length) return // never remove everything
    dispatch({ type: 'set', value: next })
  }
  const play = () => {
    const eng = engine.current
    if (!eng) return
    if (eng.playing) {
      eng.stop()
      setPlaying(false)
      return
    }
    const [from, until] = loop && selection ? selection : [playhead, Infinity]
    eng.play(segs, from, until)
    setPlaying(true)
  }
  const seek = (time: number) => {
    setPlayhead(time)
    if (engine.current?.playing) engine.current.play(segs, time)
  }
  const splitHere = () => apply(E.split(segs, playhead))
  const deleteSelection = () => {
    if (selection) {
      apply(E.deleteRange(segs, selection[0], selection[1]))
      setSelection(null)
    } else {
      const i = E.segmentAt(segs, playhead)
      if (i >= 0 && segs.length > 1) apply(E.deleteSegment(segs, i))
    }
  }

  // ---- keyboard ----
  const actions = useRef({ play, splitHere, deleteSelection })
  actions.current = { play, splitHere, deleteSelection }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e.target) || document.querySelector('dialog[open]')) return
      const mod = e.metaKey || e.ctrlKey
      if (e.code === 'Space') {
        e.preventDefault()
        actions.current.play()
      } else if (mod && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        dispatch({ type: e.shiftKey ? 'redo' : 'undo' })
      } else if (mod && e.key.toLowerCase() === 'y') {
        e.preventDefault()
        dispatch({ type: 'redo' })
      } else if (!mod && e.key.toLowerCase() === 's') {
        e.preventDefault()
        actions.current.splitHere()
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault()
        actions.current.deleteSelection()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // ---- final render ----
  const render = useApiMutation((c, id: string) => api(c, 'POST', `/songs/${id}/render`, { target: 'final' }))
  const finalAudio = useRef<HTMLAudioElement>(null)
  const listenFinal = () => {
    engine.current?.stop()
    setPlaying(false)
    render.mutate(song.id, { onSuccess: () => void qc.invalidateQueries({ queryKey: keys.songs }) })
  }
  const finalReady = song.final.status === 'ready' && saving !== 'saving'

  if (loadError) return <p className="warning">{t(`errors.${loadError}`)}</p>
  if (!duration) return <div className="spinner" aria-label={t('common.loading')} />

  const width = timelineWidth || 800
  return (
    <div className="editor" ref={box}>
      <div className="transport" role="toolbar" aria-label={t('editor.transport')}>
        <button className="transport-btn" onClick={() => seek(0)} aria-label={t('editor.to_start')} title={t('editor.to_start')}>
          ⏮
        </button>
        <button className="transport-btn transport-play" onClick={play} aria-label={playing ? t('player.pause') : t('player.play')}>
          {playing ? '❚❚' : '▶'}
        </button>
        <button
          className={`transport-btn${loop ? ' on' : ''}`}
          onClick={() => setLoop((l) => !l)}
          disabled={!selection}
          aria-pressed={loop}
          aria-label={t('editor.loop')}
          title={t('editor.loop')}
        >
          ⟳
        </button>
        <span className="lcd">
          <span>{formatDuration(playhead)}</span>
          <span className="lcd-dim"> / {formatDuration(duration)}</span>
          {hasBeats && <span className="lcd-dim lcd-bpm">{Math.round((beats.data?.bpm ?? 0) * tempo)} BPM</span>}
        </span>
        <button
          className={`transport-btn transport-text${snapOn ? ' on' : ''}`}
          onClick={() => setSnapOn((v) => !v)}
          aria-pressed={snapOn}
          title={hasBeats ? t('editor.snap_beats', { bpm: Math.round((beats.data?.bpm ?? 0) * tempo) }) : t('editor.snap_time')}
        >
          {t('editor.snap')}
        </button>
        <div className="transport-group">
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
        <span className="transport-status">
          {t('editor.final_duration', { duration: formatDuration(E.outputDuration(segs)) })} ·{' '}
          {saving === 'saving' ? t('editor.saving') : saving === 'error' ? t('editor.save_error') : t('editor.saved')}
        </span>
      </div>

      <div className="editor-toolbar" role="toolbar" aria-label={t('editor.toolbar')}>
        <div className="toolbar-group">
          <button className="btn btn-small" onClick={() => apply(E.trimStart(segs, playhead))} title={t('editor.trim_start_hint')}>
            ⇤ {t('editor.trim_start')}
          </button>
          <button className="btn btn-small" onClick={() => apply(E.trimEnd(segs, playhead))} title={t('editor.trim_end_hint')}>
            {t('editor.trim_end')} ⇥
          </button>
          <button className="btn btn-small" onClick={splitHere} title={t('editor.split_hint')}>
            ✂ {t('editor.split')} <kbd>S</kbd>
          </button>
          <button className="btn btn-small" onClick={deleteSelection} title={t('editor.delete_hint')}>
            {selection ? t('editor.delete_selection') : t('editor.delete_part')} <kbd>⌫</kbd>
          </button>
        </div>
        <div className="toolbar-group">
          <button className="btn btn-small" onClick={() => apply(E.endAt(segs, playhead, END_FADE_S))} title={t('editor.end_fade_hint')}>
            {t('editor.end_fade')}
          </button>
          <button className="btn btn-small" onClick={() => apply(E.endAt(segs, playhead, 0))} title={t('editor.end_stop_hint')}>
            {t('editor.end_stop')}
          </button>
        </div>
        <div className="toolbar-group">
          <button className="btn btn-small" onClick={() => dispatch({ type: 'undo' })} disabled={!history.past.length} aria-label={t('editor.undo')} title={t('editor.undo')}>
            ↶
          </button>
          <button className="btn btn-small" onClick={() => dispatch({ type: 'redo' })} disabled={!history.future.length} aria-label={t('editor.redo')} title={t('editor.redo')}>
            ↷
          </button>
        </div>
      </div>

      <Timeline
        duration={duration}
        peaks={peaks.data ?? null}
        segs={segs}
        selection={selection}
        playhead={playhead}
        grid={snapOn || hasBeats ? grid : []}
        strongEvery={hasBeats ? 4 : 1}
        view={view}
        onView={setView}
        snapTime={snapTime}
        onSeek={seek}
        onSelect={setSelection}
        onWidth={setTimelineWidth}
        onFade={(i, which, seconds, phase) => {
          const next = E.setFade(segs, i, which, snapOn ? Math.max(0, seconds) : seconds)
          dispatch({ type: 'transient', value: next })
          if (phase === 'end') dispatch({ type: 'commit' })
        }}
      />

      {!hasBeats && beats.data?.status === 'pending' && <p className="muted small">{t('editor.detecting_beats')}</p>}

      <section className="card">
        <div className="row row-between">
          <div>
            <h3>{t('editor.final_title')}</h3>
            <p className="muted small">{t('editor.final_hint')}</p>
          </div>
          {!finalReady && (
            <button className="btn btn-primary" onClick={listenFinal} disabled={song.final.status === 'queued' || song.final.status === 'running' || saving === 'saving'}>
              {t('editor.final_render')}
            </button>
          )}
        </div>
        {(song.final.status === 'queued' || song.final.status === 'running') && (
          <>
            <ProgressBar value={song.final.status === 'running' ? (song.final.progress ?? 0) : null} label={t('editor.final_rendering')} />
            <Eta seconds={song.final.eta_s} />
          </>
        )}
        {song.final.status === 'failed' && (
          <p className="warning small">{t(`errors.${song.final.error_code}`, { defaultValue: t('errors.internal_error') })}</p>
        )}
        {render.error && <p className="warning small">{t(`errors.${errorCode(render.error)}`, { defaultValue: t('errors.internal_error') })}</p>}
        {finalReady && (
          <audio ref={finalAudio} controls preload="metadata" src={mediaUrl(conn, `/songs/${song.id}/audio?stem=final&k=${encodeURIComponent(JSON.stringify(song.edits))}`)} className="final-audio" />
        )}
      </section>
    </div>
  )
}
