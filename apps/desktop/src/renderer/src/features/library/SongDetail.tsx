import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { errorCode, type Song, type Stem } from '../../api/client'
import { songsApi, useApiMutation, useSongInfo } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { StemPlayer } from '../../components/StemPlayer'
import { formatDuration } from '../../lib/format'
import { keyName } from '../../lib/music'
import { Editor } from '../editor/Editor'
import { PitchTempoCard } from '../editor/PitchTempoCard'
import { EditorGate } from '../editor/EditorGate'
import { LeadSheetCard } from '../leadsheet/LeadSheetCard'
import { SeparationCard } from './SeparationCard'
import { SongInfoCard } from './SongInfoCard'
import { StemMixer } from './StemMixer'

type Tab = 'vocals' | 'pitch' | 'edit' | 'sheet' | 'info'

export function SongDetail({ song, onPractice, onDeleted }: { song: Song; onPractice: () => void; onDeleted: () => void }) {
  const { t } = useTranslation()
  const remove = useApiMutation(songsApi.remove)
  const saveOriginal = useApiMutation(songsApi.saveOriginal, [])
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [tab, setTab] = useState<Tab>('vocals')
  const tabs: Tab[] = ['vocals', 'pitch', 'edit', 'sheet', 'info']
  const songKey = useSongInfo(song.id).data?.key
  const ready = song.separation.status === 'ready'
  const available: Stem[] = ready ? ['original', 'instrumental', 'vocals'] : ['original']
  const stemsMixer = ready && song.separation_mode === 'stems'

  const startSaveOriginal = async () => {
    const extension = song.original_filename.split('.').pop()?.toLowerCase() ?? ''
    const destPath = await window.setPronto.pickAudioDestination(song.title, extension, t('library.save_original_title'))
    if (destPath) saveOriginal.mutate({ id: song.id, destPath })
  }

  return (
    <article className="song-detail" aria-labelledby="song-title">
      <header className="row row-between">
        <div>
          <h2 id="song-title">{song.title}</h2>
          <p className="muted">
            {song.artist ? `${song.artist} · ` : ''}
            {[formatDuration(song.duration_s), songKey && keyName(songKey), song.bpm && `${Math.round(song.bpm)} BPM`, song.original_filename].filter(Boolean).join(' · ')}
          </p>
        </div>
        <div className="row-inline">
          <button className="btn btn-small btn-primary" onClick={onPractice} title={t('practice.open_hint')}>
            {t('practice.open')}
          </button>
          <button
            className="btn btn-small"
            onClick={() => void startSaveOriginal()}
            disabled={saveOriginal.isPending}
            title={t('library.save_original_hint')}
          >
            {t('library.save_original')}
          </button>
          <button className="btn btn-small" onClick={() => setConfirmDelete(true)}>
            {t('library.delete')}
          </button>
        </div>
      </header>
      {saveOriginal.data && (
        <p className="ok row-inline" role="status">
          ✓ {t('library.save_original_done')}
          <button className="btn btn-small" onClick={() => void window.setPronto.showInFolder(saveOriginal.data.path)}>
            {t('export.open_folder')}
          </button>
        </p>
      )}
      {saveOriginal.error && (
        <p className="warning small" role="alert">
          {t(`errors.${errorCode(saveOriginal.error)}`, { defaultValue: t('errors.internal_error') })}
        </p>
      )}

      <div className="tabs" role="tablist" aria-label={t('song_tabs.label')}>
        {tabs.map((id) => (
          <button
            key={id}
            role="tab"
            id={`tab-${id}`}
            aria-selected={tab === id}
            aria-controls={`panel-${id}`}
            className={`tab ${tab === id ? 'active' : ''}`}
            onClick={() => setTab(id)}
          >
            {t(`song_tabs.${id}`)}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tab-panel">
        {tab === 'vocals' && (
          <>
            {stemsMixer ? (
              <StemMixer song={song} />
            ) : (
              <StemPlayer songId={song.id} available={available} preferred={ready ? 'instrumental' : 'original'} />
            )}
            <SeparationCard song={song} />
          </>
        )}
        {tab === 'pitch' && <PitchTempoCard song={song} />}
        {tab === 'edit' && (
          <EditorGate song={song} onGoTo={setTab}>
            <Editor song={song} />
          </EditorGate>
        )}
        {tab === 'sheet' && <LeadSheetCard song={song} />}
        {tab === 'info' && <SongInfoCard song={song} />}
      </div>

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
        {song.setlist_count > 0 && <p className="warning small">{t('library.delete_in_setlists', { count: song.setlist_count })}</p>}
      </ConfirmDialog>
    </article>
  )
}
