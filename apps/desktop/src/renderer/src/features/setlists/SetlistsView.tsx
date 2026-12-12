import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { setlistsApi, SETLIST_KEYS, useApiMutation, useSetlist, useSetlists } from '../../api/hooks'
import { formatDuration } from '../../lib/format'
import { LivePlayer } from '../player/LivePlayer'
import { SetlistDetail } from './SetlistDetail'

export function SetlistsView() {
  const { t } = useTranslation()
  const list = useSetlists()
  const [selected, setSelected] = useState<string | null>(null)
  const [playing, setPlaying] = useState(false)
  const detail = useSetlist(selected)
  const create = useApiMutation(setlistsApi.create, SETLIST_KEYS)
  const summaries = list.data ?? []

  useEffect(() => {
    if (!selected && summaries.length) setSelected(summaries[0].id)
    if (selected && list.data && !summaries.some((s) => s.id === selected)) setSelected(summaries[0]?.id ?? null)
  }, [selected, summaries, list.data])

  const newSetlist = () => create.mutate(t('setlists.new_name'), { onSuccess: (s) => setSelected(s.id) })

  if (playing && detail.data) return <LivePlayer setlist={detail.data} onExit={() => setPlaying(false)} />

  return (
    <div className="library">
      <aside className="library-list">
        <button className="btn btn-primary" onClick={newSetlist} disabled={create.isPending}>
          + {t('setlists.new')}
        </button>
        {summaries.length === 0 && <p className="muted">{t('setlists.none')}</p>}
        <ul className="song-list" aria-label={t('nav.setlists')}>
          {summaries.map((s) => (
            <li key={s.id}>
              <button className={`song-row ${s.id === selected ? 'selected' : ''}`} title={s.name} onClick={() => setSelected(s.id)}>
                <span className="song-title">{s.name}</span>
                <span className="song-meta muted">
                  {t('setlists.summary', { count: s.item_count, duration: formatDuration(s.total_duration_s) })}
                </span>
                <span className={`chip ${s.item_count && s.ready_count === s.item_count ? 'chip-ok' : s.preparing ? 'chip-busy' : ''}`}>
                  {s.item_count && s.ready_count === s.item_count ? `✓ ${t('setlists.ready_short')}` : s.preparing ? t('setlists.preparing_short') : `${s.ready_count}/${s.item_count}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <section className="library-detail">
        {detail.data && (
          <SetlistDetail
            key={detail.data.id}
            setlist={detail.data}
            onPlay={() => setPlaying(true)}
            onDeleted={() => setSelected(null)}
            onDuplicated={setSelected}
          />
        )}
      </section>
    </div>
  )
}
