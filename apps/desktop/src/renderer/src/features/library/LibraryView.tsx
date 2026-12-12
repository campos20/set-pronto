import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { errorCode } from '../../api/client'
import { songsApi, useApiMutation, useSongs } from '../../api/hooks'
import { PracticeView } from '../practice/PracticeView'
import { DropZone } from './DropZone'
import { YoutubeImport } from './YoutubeImport'
import { SongDetail } from './SongDetail'
import { SongList } from './SongList'

export function LibraryView() {
  const { t } = useTranslation()
  const songs = useSongs()
  const importer = useApiMutation(songsApi.importPaths)
  const [selected, setSelected] = useState<string | null>(null)
  const [practising, setPractising] = useState(false)

  const list = songs.data ?? []
  const current = list.find((s) => s.id === selected) ?? null
  useEffect(() => {
    if (!current && list.length) setSelected(list[0].id)
  }, [current, list])

  const onPaths = (paths: string[]) => importer.mutate(paths)

  if (songs.isPending) return <div className="spinner" aria-label={t('common.loading')} />
  if (songs.error) return <p className="warning">{t(`errors.${errorCode(songs.error)}`)}</p>

  if (list.length === 0) {
    return (
      <div className="empty">
        <h2>{t('library.empty_title')}</h2>
        <ol className="steps">
          <li>{t('onboarding.step1')}</li>
          <li>{t('onboarding.step2')}</li>
          <li>{t('onboarding.step3')}</li>
        </ol>
        <DropZone onPaths={onPaths} busy={importer.isPending} />
        <p className="muted small">{t('youtube.or')}</p>
        <YoutubeImport />
      </div>
    )
  }

  // Takes the place of the library (instead of covering it), so nothing else plays or reacts to keys.
  if (practising && current) return <PracticeView key={current.id} song={current} onExit={() => setPractising(false)} />

  return (
    <div className="library">
      <aside className="library-list">
        <DropZone onPaths={onPaths} compact busy={importer.isPending} />
        <YoutubeImport />
        <SongList songs={list} selectedId={selected} onSelect={setSelected} />
      </aside>
      <section className="library-detail">
        {current ? <SongDetail key={current.id} song={current} onPractice={() => setPractising(true)} onDeleted={() => setSelected(null)} /> : null}
      </section>
    </div>
  )
}
