import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSongs } from '../../api/hooks'
import { formatDuration } from '../../lib/format'

type Props = { open: boolean; onAdd: (songIds: string[]) => void; onClose: () => void }

export function AddSongsDialog({ open, onAdd, onClose }: Props) {
  const { t } = useTranslation()
  const songs = useSongs()
  const ref = useRef<HTMLDialogElement>(null)
  const [picked, setPicked] = useState<string[]>([])
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) {
      setPicked([])
      d.showModal()
    }
    if (!open && d.open) d.close()
  }, [open])
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]))
  const list = songs.data ?? []
  return (
    <dialog ref={ref} className="dialog dialog-wide" onCancel={(e) => (e.preventDefault(), onClose())}>
      <h2>{t('setlists.add_title')}</h2>
      {list.length === 0 ? (
        <p className="muted">{t('setlists.add_empty')}</p>
      ) : (
        <ul className="pick-list">
          {list.map((s) => (
            <li key={s.id}>
              <label className={`pick ${picked.includes(s.id) ? 'checked' : ''}`}>
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
                <span className="pick-title">{s.title}</span>
                <span className="muted small">{s.artist ? `${s.artist} · ` : ''}{formatDuration(s.output_duration_s)}</span>
                {picked.includes(s.id) && <span className="chip chip-busy">{picked.indexOf(s.id) + 1}</span>}
              </label>
            </li>
          ))}
        </ul>
      )}
      <div className="row row-end">
        <button className="btn" onClick={onClose}>
          {t('common.cancel')}
        </button>
        <button className="btn btn-primary" disabled={!picked.length} onClick={() => onAdd(picked)}>
          {t('setlists.add_confirm', { count: picked.length })}
        </button>
      </div>
    </dialog>
  )
}
