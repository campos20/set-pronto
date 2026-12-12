// The website is published in every language of the app: the list comes from the app's own i18n setup.
import { readFileSync } from 'node:fs'

const source = readFileSync(new URL('../apps/desktop/src/renderer/src/i18n/index.ts', import.meta.url), 'utf8')

/** @type {{ code: string, label: string }[]} First one is the app's default. */
export const languages = [...source.matchAll(/\{ code: '([^']+)', label: '([^']+)' \}/g)].map(([, code, label]) => ({ code, label }))
if (!languages.length) throw new Error('No languages found in the app (LANGUAGES in i18n/index.ts changed shape?)')
