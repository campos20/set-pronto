import { useState } from 'react'
import { useTranslation } from 'react-i18next'

const EXTENSIONS = ['.mp3', '.wav', '.flac', '.m4a', '.aac', '.ogg', '.aif', '.aiff']

type Props = { onPaths: (paths: string[]) => void; compact?: boolean; busy?: boolean }

export function DropZone({ onPaths, compact, busy }: Props) {
  const { t } = useTranslation()
  const [over, setOver] = useState(false)
  const [rejected, setRejected] = useState<string[]>([])

  const accept = (files: File[]) => {
    const ok: string[] = []
    const bad: string[] = []
    for (const f of files) {
      const lower = f.name.toLowerCase()
      if (EXTENSIONS.some((e) => lower.endsWith(e))) ok.push(window.setPronto.getPathForFile(f))
      else bad.push(f.name)
    }
    setRejected(bad)
    if (ok.length) onPaths(ok)
  }

  return (
    <div
      className={`dropzone ${over ? 'over' : ''} ${compact ? 'compact' : ''}`}
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        accept(Array.from(e.dataTransfer.files))
      }}
    >
      <p className={compact ? '' : 'dropzone-title'}>{t('library.drop_here')}</p>
      <button
        className="btn btn-primary"
        disabled={busy}
        onClick={async () => {
          const paths = await window.setPronto.pickAudioFiles()
          if (paths.length) onPaths(paths)
        }}
      >
        {t('library.choose_files')}
      </button>
      {!compact && <p className="muted small">{t('library.formats')}</p>}
      {rejected.length > 0 && (
        <p className="warning small" role="alert">
          {t('library.rejected', { count: rejected.length, names: rejected.join(', ') })}
        </p>
      )}
    </div>
  )
}
