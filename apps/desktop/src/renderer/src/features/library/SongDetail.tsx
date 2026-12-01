import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Song, Stem } from '../../api/client'
import { songsApi, useApiMutation } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { StemPlayer } from '../../components/StemPlayer'
import { formatDuration } from '../../lib/format'
import { SeparationCard } from './SeparationCard'

export function SongDetail({ song, onDeleted }: { song: Song; onDeleted: () => void }) {
  const { t } = useTranslation()
  const remove = useApiMutation(songsApi.remove)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const ready = song.separation.status === 'ready'
  const available: Stem[] = ready ? ['original', 'instrumental', 'vocals'] : ['original']

  return (
    <article className="song-detail" aria-labelledby="song-title">
      <header className="row row-between">
        <div>
          <h2 id="song-title">{song.title}</h2>
          <p className="muted">
            {song.artist ? `${song.artist} · ` : ''}
            {formatDuration(song.duration_s)} · {song.original_filename}
          </p>
        </div>
        <button className="btn btn-small" onClick={() => setConfirmDelete(true)}>
          {t('library.delete')}
        </button>
      </header>

      <StemPlayer songId={song.id} available={available} preferred={ready ? 'instrumental' : 'original'} />
      <SeparationCard song={song} />

      <ConfirmDialog
        open={confirmDelete}
        title={t('library.delete_title', { title: song.title })}
        confirmLabel={t('library.delete')}
        danger
        onConfirm={() => {
          setConfirmDelete(false)
          remove.mutate(song.id, { onSuccess: onDeleted })
        }}
        onCancel={() => setConfirmDelete(false)}
      >
        <p>{t('library.delete_body')}</p>
      </ConfirmDialog>
    </article>
  )
}
