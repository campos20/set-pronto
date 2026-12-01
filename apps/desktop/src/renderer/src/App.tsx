import { useTranslation } from 'react-i18next'
import { StatusScreen } from './features/status/StatusScreen'
import { LANGUAGES, setLanguage, type LanguageCode } from './i18n'

export function App() {
  const { t, i18n } = useTranslation()
  return (
    <div className="app">
      <header className="app-header">
        <div>
          <h1>{t('app.name')}</h1>
          <p className="muted">{t('app.tagline')}</p>
        </div>
        <label className="lang">
          <span>{t('settings.language')}</span>
          <select
            value={i18n.language}
            onChange={(e) => setLanguage(e.target.value as LanguageCode)}
          >
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>
                {l.label}
              </option>
            ))}
          </select>
        </label>
      </header>
      <main className="app-main">
        <StatusScreen />
      </main>
    </div>
  )
}
