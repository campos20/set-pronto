import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { mediaUrl, type LeadSheetBars, type Song, type SoloList } from '../../api/client'
import { songsApi, useApiMutation, useConnection, useLeadSheetBars } from '../../api/hooks'

type Bar = LeadSheetBars['bars'][number]
type Source = SoloList['source']

const marked = (bar: Bar, solos: SoloList) => {
  const mid = (bar.start_s + bar.end_s) / 2
  return solos.regions.some((r) => r.src_start <= mid && mid < r.src_end)
}

/**
 * The song's bars with their chords: the musician marks the ones they solo over, and only those
 * get notes in the lead sheet. Each bar can be heard (original audio) to find the solo.
 */
export function SoloBars({ song }: { song: Song }) {
  const { t } = useTranslation()
  const conn = useConnection()
  const bars = useLeadSheetBars(song)
  const save = useApiMutation(songsApi.update)
  const [solos, setSolos] = useState<SoloList>(song.solos)
  const [anchor, setAnchor] = useState<number | null>(null)
  const [playing, setPlaying] = useState<number | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)

  useEffect(() => setSolos(song.solos), [song.solos])
  useEffect(() => () => audio.current?.pause(), [])

  const list = bars.data?.status === 'ready' ? bars.data.bars : []
  if (bars.data?.status !== 'ready') {
    return <p className="muted small">{t('leadsheet.solos_after_first')}</p>
  }

  const store = (next: SoloList) => {
    setSolos(next)
    save.mutate({ id: song.id, fields: { solos: next } })
  }

  const toggle = (index: number, range: boolean) => {
    const on = !marked(list[index], solos)
    const from = range && anchor !== null ? Math.min(anchor, index) : index
    const to = range && anchor !== null ? Math.max(anchor, index) : index
    const chosen = new Set(list.flatMap((b, i) => (marked(b, solos) ? [i] : [])))
    for (let i = from; i <= to; i++) {
      if (list[i].removed) continue
      if (on) chosen.add(i)
      else chosen.delete(i)
    }
    setAnchor(index)
    store({ ...solos, regions: [...chosen].sort((a, b) => a - b).map((i) => ({ src_start: list[i].start_s, src_end: list[i].end_s })) })
  }

  const play = (index: number) => {
    const el = audio.current ?? (audio.current = new Audio(mediaUrl(conn, `/songs/${song.id}/audio?stem=original`)))
    if (playing === index) {
      el.pause()
      setPlaying(null)
      return
    }
    const bar = list[index]
    el.currentTime = bar.start_s
    el.ontimeupdate = () => {
      if (el.currentTime >= bar.end_s) {
        el.pause()
        setPlaying(null)
      }
    }
    void el.play().catch(() => setPlaying(null))
    setPlaying(index)
  }

  const count = list.filter((b) => marked(b, solos)).length
  const sources = [...new Set<Source>(['auto', ...(song.solo_sources as Source[]), solos.source])]

  return (
    <div className="solo-bars">
      <h4>{t('leadsheet.solos_title')}</h4>
      <p className="muted small">{t('leadsheet.solos_intro')}</p>
      <div className="bar-grid" role="group" aria-label={t('leadsheet.solos_title')}>
        {list.map((bar, i) => {
          const on = marked(bar, solos)
          return (
            <div key={i} className={`bar-cell${on ? ' bar-on' : ''}${bar.removed ? ' bar-removed' : ''}`}>
              <button
                className="bar-toggle"
                aria-pressed={on}
                disabled={bar.removed}
                title={bar.removed ? t('leadsheet.bar_removed') : undefined}
                onClick={(e) => toggle(i, e.shiftKey)}
              >
                <span className="bar-number">{i + 1}</span>
                <span className="bar-chords">{bar.chords.join(' ') || '—'}</span>
              </button>
              <button
                className="bar-play"
                aria-label={playing === i ? t('leadsheet.bar_stop', { n: i + 1 }) : t('leadsheet.bar_play', { n: i + 1 })}
                onClick={() => play(i)}
              >
                {playing === i ? '■' : '▶'}
              </button>
            </div>
          )
        })}
      </div>
      <div className="row row-between">
        <span className="muted small">
          {count ? t('leadsheet.solos_count', { count }) : t('leadsheet.solos_none')}
        </span>
        {count > 0 && (
          <button className="btn btn-small" onClick={() => store({ ...solos, regions: [] })}>
            {t('leadsheet.solos_clear')}
          </button>
        )}
      </div>
      {count > 0 && (
        <details className="advanced">
          <summary>{t('common.advanced')}</summary>
          <label className="row-inline">
            <span>{t('leadsheet.solo_source')}</span>
            <select value={solos.source} onChange={(e) => store({ ...solos, source: e.target.value as Source })}>
              {sources.map((s) => (
                <option key={s} value={s}>
                  {t(`leadsheet.source_${s}`)}
                </option>
              ))}
            </select>
          </label>
        </details>
      )}
    </div>
  )
}
