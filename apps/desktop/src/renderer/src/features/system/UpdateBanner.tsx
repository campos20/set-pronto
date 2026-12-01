import { useTranslation } from 'react-i18next'
import { useUpdates } from './useUpdates'

/** Shown in the top bar only when there is something to do about an update. */
export function UpdateBanner() {
  const { t } = useTranslation()
  const u = useUpdates()
  if (u.status === 'ready' && u.canRestart) {
    return (
      <div className="update-banner" role="status">
        <span>{t('updates.ready', { version: u.version })}</span>
        <button className="btn btn-small btn-primary" onClick={() => void window.setPronto.installUpdate()}>
          {t('updates.restart')}
        </button>
      </div>
    )
  }
  if (u.status === 'available' && u.mode === 'notify') {
    return (
      <div className="update-banner" role="status">
        <span>{t('updates.available', { version: u.version })}</span>
        <button className="btn btn-small btn-primary" onClick={() => void window.setPronto.openReleasePage()}>
          {t('updates.download_page')}
        </button>
      </div>
    )
  }
  return null
}
