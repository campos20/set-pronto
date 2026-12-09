import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, errorCode, type Setlist, type SetlistItem } from '../../api/client'
import { setlistsApi, SETLIST_KEYS, useApiMutation } from '../../api/hooks'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { ProgressBar } from '../../components/Progress'
import { formatBytes, formatDuration } from '../../lib/format'
import { AddSongsDialog } from './AddSongsDialog'
import { ExportDialog } from './ExportDialog'

type Props = { setlist: Setlist; onPlay: () => void; onDeleted: () => void; onDuplicated: (id: string) => void }

const GAPS = [0, 2, 3, 5, 8, 10]

function fmtLufs(x: number | null | undefined, locale: string): string {
  return x == null ? '–' : x.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
}

function ItemStatus({ item }: { item: SetlistItem }) {
  const { t, i18n } = useTranslation()
  if (item.status === 'ready') {
    const lo = item.loudness
    return (
      <span className="item-status">
        <span className="chip chip-ok">✓ {t('setlists.item_ready')}</span>
        {lo && (
          <span className="muted tiny" title={t('setlists.loudness_hint')}>
            {fmtLufs(lo.lufs_before, i18n.language)} → {fmtLufs(lo.lufs_after, i18n.language)} LUFS
          </span>
        )}
      </span>
    )
  }
  if (item.status === 'running' || item.status === 'queued') {
    const step = item.step === 'separate' ? t('setlists.step_separate') : t('setlists.step_render')
    return (
      <span className="item-status">
        <span className="chip chip-busy">{item.status === 'queued' ? t('jobs.status_queued') : `${step} ${Math.round((item.progress ?? 0) * 100)}%`}</span>
      </span>
    )
  }
  if (item.status === 'failed') {
    return (
      <span className="item-status">
        <span className="chip chip-error" title={t(`errors.${item.error_code}`, { defaultValue: '' })}>
          {t('status_chip.failed')}
        </span>
      </span>
    )
  }
  return (
    <span className="item-status">
      <span className="chip">{t('setlists.item_not_ready')}</span>
    </span>
  )
}

export function SetlistDetail({ setlist, onPlay, onDeleted, onDuplicated }: Props) {
  const { t, i18n } = useTranslation()
  const update = useApiMutation(setlistsApi.update, SETLIST_KEYS)
  const setItems = useApiMutation(setlistsApi.setItems, SETLIST_KEYS)
  const prepare = useApiMutation(setlistsApi.prepare, SETLIST_KEYS)
  const duplicate = useApiMutation(setlistsApi.duplicate, SETLIST_KEYS)
  const remove = useApiMutation(setlistsApi.remove, SETLIST_KEYS)
  const [name, setName] = useState(setlist.name)
  const [order, setOrder] = useState<SetlistItem[]>(setlist.items)
  const [dragging, setDragging] = useState<number | null>(null)
  const [adding, setAdding] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [consent, setConsent] = useState<number | null>(null)
  const [confirm, setConfirm] = useState<'delete' | { remove: number } | null>(null)

  useEffect(() => setName(setlist.name), [setlist.id, setlist.name])
  // Follow the server unless a reorder is being saved.
  useEffect(() => {
    if (!setItems.isPending) setOrder(setlist.items)
  }, [setlist.items, setItems.isPending])

  const save = (items: SetlistItem[]) => {
    setOrder(items)
    setItems.mutate({
      id: setlist.id,
      items: items.map((i) => ({ id: i.id, song_id: i.song.id, between_override: i.between_override }))
    })
  }
  const move = (from: number, to: number) => {
    if (to < 0 || to >= order.length || from === to) return
    const next = [...order]
    const [it] = next.splice(from, 1)
    next.splice(to, 0, it)
    save(next)
  }
  const startPrepare = async (allowDownload: boolean) => {
    try {
      await prepare.mutateAsync({ id: setlist.id, allowDownload })
      setConsent(null)
    } catch (err) {
      if (err instanceof ApiError && err.errorCode === 'model_not_installed') setConsent(Number(err.details.download_bytes ?? 0))
    }
  }

  const ready = setlist.item_count > 0 && setlist.ready_count === setlist.item_count
  return (
    <article className="setlist-detail" aria-labelledby="setlist-name">
      <header className="row row-between">
        <input
          id="setlist-name"
          className="title-input"
          value={name}
          aria-label={t('setlists.name')}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => name.trim() && name !== setlist.name && update.mutate({ id: setlist.id, fields: { name: name.trim() } })}
          onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
        />
        <div className="row-inline">
          <button
            className="btn btn-small"
            onClick={() => duplicate.mutate({ id: setlist.id, name: t('setlists.copy_name', { name: setlist.name }) }, { onSuccess: (s) => onDuplicated(s.id) })}
          >
            {t('setlists.duplicate')}
          </button>
          <button className="btn btn-small" onClick={() => setConfirm('delete')}>
            {t('setlists.delete')}
          </button>
        </div>
      </header>

      <section className="card setlist-settings">
        <fieldset className="row-inline">
          <legend className="pt-label">{t('setlists.between')}</legend>
          {(['stop', 'auto'] as const).map((mode) => (
            <label key={mode} className="row-inline">
              <input type="radio" name="between" checked={setlist.between_songs === mode} onChange={() => update.mutate({ id: setlist.id, fields: { between_songs: mode } })} />
              {t(`setlists.between_${mode}`)}
            </label>
          ))}
          {setlist.between_songs === 'auto' && (
            <label className="row-inline">
              {t('setlists.gap')}
              <select value={setlist.gap_s} onChange={(e) => update.mutate({ id: setlist.id, fields: { gap_s: Number(e.target.value) } })}>
                {GAPS.map((g) => (
                  <option key={g} value={g}>
                    {t('setlists.gap_seconds', { count: g })}
                  </option>
                ))}
              </select>
            </label>
          )}
        </fieldset>
        <details className="advanced">
          <summary>{t('common.advanced')}</summary>
          <div className="row-inline">
            <label className="row-inline small">
              {t('setlists.target_lufs')}
              <input type="number" step={0.5} min={-30} max={-6} defaultValue={setlist.target_lufs} className="num" onBlur={(e) => update.mutate({ id: setlist.id, fields: { target_lufs: Number(e.target.value) } })} />
            </label>
            <label className="row-inline small">
              {t('setlists.target_tp')}
              <input type="number" step={0.5} min={-6} max={0} defaultValue={setlist.target_tp} className="num" onBlur={(e) => update.mutate({ id: setlist.id, fields: { target_tp: Number(e.target.value) } })} />
            </label>
          </div>
          <p className="muted small">{t('setlists.loudness_explain')}</p>
        </details>
      </section>

      {order.length === 0 ? (
        <div className="empty">
          <p className="muted">{t('setlists.empty')}</p>
        </div>
      ) : (
        <ol className="setlist-items" aria-label={t('setlists.songs')}>
          {order.map((item, i) => (
            <li
              key={item.id}
              className={`setlist-item ${dragging === i ? 'dragging' : ''}`}
              draggable
              onDragStart={() => setDragging(i)}
              onDragEnd={() => setDragging(null)}
              onDragOver={(e) => e.preventDefault()}
              onDrop={() => {
                if (dragging !== null) move(dragging, i)
                setDragging(null)
              }}
            >
              <span className="drag-handle" aria-hidden="true">
                ⋮⋮
              </span>
              <span className="item-number">{i + 1}</span>
              <span className="item-main">
                <span className="item-title">{item.song.title}</span>
                <span className="muted small">
                  {[
                    item.song.artist,
                    item.song.separation_mode === 'stems'
                      ? t('setlists.stems_chip')
                      : item.song.separation_mode !== 'original'
                        ? t('setlists.badge_no_vocals')
                        : null,
                    item.song.pitch_semitones ? t('setlists.badge_key', { st: item.song.pitch_semitones > 0 ? `+${item.song.pitch_semitones}` : item.song.pitch_semitones }) : null,
                    item.song.tempo_ratio !== 1 ? `${Math.round(item.song.tempo_ratio * 100)}%` : null,
                    item.song.edited ? t('setlists.badge_edited') : null,
                    formatDuration(item.duration_s)
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </span>
              <ItemStatus item={item} />
              <select
                className="small"
                value={item.between_override ?? ''}
                aria-label={t('setlists.after_song')}
                onChange={(e) => save(order.map((x, k) => (k === i ? { ...x, between_override: (e.target.value || null) as SetlistItem['between_override'] } : x)))}
              >
                <option value="">{t('setlists.after_default')}</option>
                <option value="stop">{t('setlists.after_stop')}</option>
                <option value="auto">{t('setlists.after_auto')}</option>
              </select>
              <span className="item-actions">
                <button className="btn btn-small" onClick={() => move(i, i - 1)} disabled={i === 0} aria-label={t('setlists.move_up')}>
                  ↑
                </button>
                <button className="btn btn-small" onClick={() => move(i, i + 1)} disabled={i === order.length - 1} aria-label={t('setlists.move_down')}>
                  ↓
                </button>
                <button className="btn btn-small" onClick={() => setConfirm({ remove: i })} aria-label={t('setlists.remove_song')}>
                  ✕
                </button>
              </span>
            </li>
          ))}
        </ol>
      )}

      <div className="row">
        <button className="btn" onClick={() => setAdding(true)}>
          + {t('setlists.add_songs')}
        </button>
        <span className="muted">
          {t('setlists.summary', { count: setlist.item_count, duration: formatDuration(setlist.total_duration_s) })}
        </span>
      </div>

      <section className="card show-card">
        {ready ? (
          <>
            <p className="ok">✓ {t('setlists.ready')}</p>
            <div className="row">
              <button className="btn btn-primary btn-big-inline" onClick={onPlay}>
                ▶ {t('setlists.play_show')}
              </button>
              <button className="btn" onClick={() => setExporting(true)}>
                {t('setlists.export')}
              </button>
            </div>
          </>
        ) : setlist.preparing ? (
          <>
            <p>{t('setlists.preparing', { ready: setlist.ready_count, count: setlist.item_count })}</p>
            <ProgressBar value={setlist.progress} label={t('setlists.preparing_label')} />
            <p className="muted small">{t('separation.keep_working')}</p>
          </>
        ) : (
          <>
            <p>{setlist.item_count ? t('setlists.prepare_explain') : t('setlists.prepare_empty')}</p>
            <button className="btn btn-primary" disabled={!setlist.item_count || prepare.isPending} onClick={() => void startPrepare(false)}>
              {t('setlists.prepare')}
            </button>
          </>
        )}
        {prepare.error && errorCode(prepare.error) !== 'model_not_installed' && (
          <p className="warning small">{t(`errors.${errorCode(prepare.error)}`, { defaultValue: t('errors.internal_error') })}</p>
        )}
      </section>

      <AddSongsDialog
        open={adding}
        onClose={() => setAdding(false)}
        onAdd={(ids) => {
          setAdding(false)
          setItems.mutate({
            id: setlist.id,
            items: [
              ...order.map((i) => ({ id: i.id, song_id: i.song.id, between_override: i.between_override })),
              ...ids.map((song_id) => ({ song_id }))
            ]
          })
        }}
      />
      <ExportDialog open={exporting} setlistId={setlist.id} hasStems={setlist.items.some((i) => i.stems.length > 0)} onClose={() => setExporting(false)} />
      <ConfirmDialog
        open={consent !== null}
        title={t('separation.consent_title')}
        confirmLabel={t('setlists.consent_confirm', { size: formatBytes(consent ?? 0, i18n.language) })}
        onConfirm={() => void startPrepare(true)}
        onCancel={() => setConsent(null)}
      >
        <p>{t('separation.consent_body', { size: formatBytes(consent ?? 0, i18n.language) })}</p>
        <p className="muted small">{t('separation.consent_once')}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === 'delete'}
        title={t('setlists.delete_title', { name: setlist.name })}
        confirmLabel={t('setlists.delete')}
        danger
        onConfirm={() => {
          setConfirm(null)
          remove.mutate(setlist.id, { onSuccess: onDeleted })
        }}
        onCancel={() => setConfirm(null)}
      >
        <p>{t('setlists.delete_body')}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={typeof confirm === 'object' && confirm !== null}
        title={t('setlists.remove_title')}
        confirmLabel={t('setlists.remove_song')}
        danger
        onConfirm={() => {
          if (typeof confirm === 'object' && confirm) save(order.filter((_, k) => k !== confirm.remove))
          setConfirm(null)
        }}
        onCancel={() => setConfirm(null)}
      >
        <p>{typeof confirm === 'object' && confirm ? t('setlists.remove_body', { title: order[confirm.remove]?.song.title }) : ''}</p>
      </ConfirmDialog>
    </article>
  )
}
