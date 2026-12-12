import { useTranslation } from 'react-i18next'
import type { Song } from '../../api/client'
import { formatDuration } from '../../lib/format'

export function StatusChip({ song }: { song: Song }) {
  const { t } = useTranslation()
  const s = song.separation
  const stems = song.separation_mode === 'stems'
  switch (s.status) {
    case 'ready':
      return <span className="chip chip-ok">✓ {t(stems ? 'status_chip.ready_stems' : 'status_chip.ready')}</span>
    case 'not_needed':
      return <span className="chip">{t('status_chip.original')}</span>
    case 'running':
      return <span className="chip chip-busy">{t(stems ? 'status_chip.running_stems' : 'status_chip.running', { pct: Math.round((s.progress ?? 0) * 100) })}</span>
    case 'queued':
      return <span className="chip chip-busy">{s.waiting_for_model ? t('status_chip.waiting_model') : t('status_chip.queued')}</span>
    case 'failed':
      return <span className="chip chip-error">{t('status_chip.failed')}</span>
    default:
      return <span className="chip">{t('status_chip.with_vocals')}</span>
  }
}

type Props = { songs: Song[]; selectedId: string | null; onSelect: (id: string) => void }

export function SongList({ songs, selectedId, onSelect }: Props) {
  const { t } = useTranslation()
  return (
    <ul className="song-list" aria-label={t('library.songs')}>
      {songs.map((song) => (
        <li key={song.id}>
          <button
            className={`song-row ${song.id === selectedId ? 'selected' : ''}`}
            title={song.artist ? `${song.title}\n${song.artist}` : song.title}
            onClick={() => onSelect(song.id)}
          >
            <span className="song-title">{song.title}</span>
            <span className="song-meta muted">
              {song.artist ? `${song.artist} · ` : ''}
              {formatDuration(song.duration_s)}
            </span>
            <StatusChip song={song} />
          </button>
        </li>
      ))}
    </ul>
  )
}
