import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './en.json'
import ptBR from './pt-BR.json'

export const LANGUAGES = [
  { code: 'pt-BR', label: 'Português (Brasil)' },
  { code: 'en', label: 'English' }
] as const
export type LanguageCode = (typeof LANGUAGES)[number]['code']

const STORAGE_KEY = 'set-pronto.language'

function initialLanguage(): LanguageCode {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'pt-BR' || saved === 'en') return saved
  } catch {
    // storage unavailable
  }
  return 'pt-BR'
}

export function setLanguage(code: LanguageCode): void {
  void i18n.changeLanguage(code)
  document.documentElement.lang = code
  window.setPronto?.setLanguage(code) // notifications from the main process
  try {
    localStorage.setItem(STORAGE_KEY, code)
  } catch {
    // storage unavailable
  }
}

void i18n.use(initReactI18next).init({
  resources: { 'pt-BR': { translation: ptBR }, en: { translation: en } },
  lng: initialLanguage(),
  fallbackLng: 'pt-BR',
  interpolation: { escapeValue: false }
})

document.documentElement.lang = i18n.language
window.setPronto?.setLanguage(i18n.language)

export default i18n
