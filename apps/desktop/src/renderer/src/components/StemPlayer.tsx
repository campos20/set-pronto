import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { mediaUrl, type Stem } from '../api/client'
import { useConnection } from '../api/hooks'
import { formatDuration } from '../lib/format'
import { Waveform } from './Waveform'

type Props = { songId: string; available: Stem[]; preferred: Stem }

/** Preview player: switching between original / instrumental / vocals keeps the position. */
export function StemPlayer({ songId, available, preferred }: Props) {
  const { t } = useTranslation()
  const conn = useConnection()
  const audio = useRef<HTMLAudioElement>(null)
  const [stem, setStem] = useState<Stem>(available.includes(preferred) ? preferred : 'original')
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [duration, setDuration] = useState(0)
  const resume = useRef<{ at: number; play: boolean } | null>(null)

  // Follow the best available stem when separation finishes.
  useEffect(() => {
    if (!available.includes(stem)) setStem('original')
  }, [available, stem])
  useEffect(() => {
    if (available.includes(preferred)) setStem(preferred)
  }, [available, preferred])

  const switchTo = (next: Stem) => {
    const el = audio.current
    if (el) resume.current = { at: el.currentTime, play: !el.paused }
    setStem(next)
  }

  const toggle = () => {
    const el = audio.current
    if (!el) return
    if (el.paused) void el.play()
    else el.pause()
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      if (e.code !== 'Space' || ['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON'].includes(target.tagName)) return
      e.preventDefault()
      toggle()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const stems: Stem[] = ['original', 'instrumental', 'vocals']
  return (
    <div className="player">
      <audio
        ref={audio}
        src={mediaUrl(conn, `/songs/${songId}/audio?stem=${stem}`)}
        preload="metadata"
        onLoadedMetadata={(e) => {
          setDuration(e.currentTarget.duration)
          const r = resume.current
          if (r) {
            e.currentTarget.currentTime = r.at
            if (r.play) void e.currentTarget.play()
            resume.current = null
          }
        }}
        onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
      />
      <Waveform
        songId={songId}
        stem={stem}
        position={duration ? time / duration : 0}
        label={t('player.waveform')}
        onSeek={(f) => {
          if (audio.current && duration) audio.current.currentTime = f * duration
        }}
      />
      <div className="player-controls">
        <button className="btn btn-primary btn-round" onClick={toggle} aria-label={playing ? t('player.pause') : t('player.play')}>
          {playing ? '❚❚' : '▶'}
        </button>
        <span className="time">
          {formatDuration(time)} / {formatDuration(duration)}
        </span>
        <div className="segmented" role="radiogroup" aria-label={t('player.listen_to')}>
          {stems.map((s) => (
            <button
              key={s}
              role="radio"
              aria-checked={stem === s}
              className={stem === s ? 'active' : ''}
              disabled={!available.includes(s)}
              onClick={() => switchTo(s)}
            >
              {t(`player.stem_${s}`)}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
