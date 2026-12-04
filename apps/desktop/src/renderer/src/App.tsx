import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ConnectionContext, useBackendEvents } from './api/hooks'
import { useBackend } from './api/useBackend'
import { JobsPanel, useActiveJobCount } from './features/jobs/JobsPanel'
import { LibraryView } from './features/library/LibraryView'
import { ModelsView } from './features/models/ModelsView'
import { SetlistsView } from './features/setlists/SetlistsView'
import { StatusScreen } from './features/status/StatusScreen'
import { SystemPanel } from './features/system/SystemPanel'
import { useAppInfo } from './features/system/useAppInfo'
import { UpdateBanner } from './features/system/UpdateBanner'
import { LANGUAGES, setLanguage, type LanguageCode } from './i18n'

type View = 'library' | 'setlists' | 'models' | 'system'

function JobsButton({ onClick }: { onClick: () => void }) {
  const { t } = useTranslation()
  const active = useActiveJobCount()
  return (
    <button className="btn jobs-button" onClick={onClick} aria-label={t('jobs.open', { count: active })}>
      {t('jobs.title')}
      {active > 0 && <span className="badge">{active}</span>}
    </button>
  )
}

function Shell() {
  const { t } = useTranslation()
  const [view, setView] = useState<View>('library')
  const [jobsOpen, setJobsOpen] = useState(false)
  const nav: View[] = ['library', 'setlists', 'models', 'system']
  return (
    <div className="shell">
      <nav className="sidebar" aria-label={t('nav.label')}>
        <div className="brand">{t('app.name')}</div>
        {nav.map((v) => (
          <button key={v} className={`nav-item ${view === v ? 'active' : ''}`} aria-current={view === v ? 'page' : undefined} onClick={() => setView(v)}>
            {t(`nav.${v}`)}
          </button>
        ))}
        <div className="sidebar-footer">
          <LanguagePicker />
          <AppVersion onClick={() => setView('system')} />
        </div>
      </nav>
      <main className="content">
        <div className="topbar">
          <UpdateBanner />
          <JobsButton onClick={() => setJobsOpen((o) => !o)} />
        </div>
        {view === 'library' && <LibraryView />}
        {view === 'setlists' && <SetlistsView />}
        {view === 'models' && <ModelsView />}
        {view === 'system' && (
          <div className="page system-page">
            <StatusScreen />
            <SystemPanel />
          </div>
        )}
      </main>
      {jobsOpen && <JobsPanel onClose={() => setJobsOpen(false)} />}
    </div>
  )
}

function LanguagePicker() {
  const { t, i18n } = useTranslation()
  return (
    <label className="lang">
      <span className="small muted">{t('settings.language')}</span>
      <select value={i18n.language} onChange={(e) => setLanguage(e.target.value as LanguageCode)}>
        {LANGUAGES.map((l) => (
          <option key={l.code} value={l.code}>
            {l.label}
          </option>
        ))}
      </select>
    </label>
  )
}

export function App() {
  const backend = useBackend()
  const baseUrl = backend.status === 'ready' ? backend.baseUrl : null
  const token = backend.status === 'ready' ? backend.token : null
  // Stable identity: a new object would reopen the event stream on every render.
  const conn = useMemo(() => (baseUrl && token ? { baseUrl, token } : null), [baseUrl, token])
  useBackendEvents(conn)

  if (!conn) {
    return (
      <div className="boot">
        <StatusScreen />
      </div>
    )
  }
  return (
    <ConnectionContext.Provider value={conn}>
      <Shell />
    </ConnectionContext.Provider>
  )
}

/** Always-visible version; opens the System page (about and updates). */
function AppVersion({ onClick }: { onClick: () => void }) {
  const { t } = useTranslation()
  const info = useAppInfo()
  if (!info) return null
  return (
    <button className="version-link tiny muted" onClick={onClick} title={t('about.open')}>
      {t('about.version', { version: info.version })}
    </button>
  )
}
