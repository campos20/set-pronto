// Set the app version everywhere it is recorded. The version follows Semantic Versioning 2.0.0
// (https://semver.org): MAJOR.MINOR.PATCH, optionally -prerelease (e.g. 1.2.0-rc.1).
//
//   node scripts/set-version.mjs 1.2.0      (or: pnpm set-version 1.2.0)
//
// Release tags are v<version>; the release workflow runs this with the pushed tag.
import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

// Same expression as src/shared/semver.ts (recommended by semver.org).
const SEMVER_RE =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$/

const version = (process.argv[2] ?? '').replace(/^v/, '')
if (!SEMVER_RE.test(version)) {
  console.error(`"${process.argv[2] ?? ''}" is not a SemVer version (expected MAJOR.MINOR.PATCH, e.g. 1.2.0 or 1.2.0-rc.1)`)
  process.exit(1)
}

const root = resolve(import.meta.dirname, '../../..')
const edit = (path, pattern, replacement) => {
  const file = resolve(root, path)
  const text = readFileSync(file, 'utf8')
  if (!pattern.test(text)) throw new Error(`version not found in ${path}`)
  writeFileSync(file, text.replace(pattern, replacement))
  console.log(`${path}: ${version}`)
}

edit('apps/desktop/package.json', /("version": )"[^"]*"/, `$1"${version}"`)
edit('backend/set_pronto/__init__.py', /__version__ = "[^"]*"/, `__version__ = "${version}"`)
edit('backend/pyproject.toml', /^version = "[^"]*"$/m, `version = "${version}"`)
// The lock file records the project's own version too (keeps `uv sync --frozen` consistent). `\r?` because
// Windows checkouts have CRLF line endings.
edit('backend/uv.lock', /(name = "set-pronto-backend"\r?\nversion = )"[^"]*"/, `$1"${version}"`)
