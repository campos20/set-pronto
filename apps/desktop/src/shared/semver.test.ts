import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { compareSemver, isSemver, parseSemver } from './semver'

describe('semver', () => {
  it('accepts valid versions and rejects the rest', () => {
    for (const v of ['0.1.0', '1.0.0', '10.20.30', '1.0.0-rc.1', '1.0.0-alpha.beta+exp.sha.5114f85', '1.0.0+20130313144700']) {
      expect(isSemver(v), v).toBe(true)
    }
    for (const v of ['1', '1.0', 'v1.0.0', '01.0.0', '1.0.0-', '1.0.0-01', '1.0.0+', '1.0.0.0', '']) {
      expect(isSemver(v), v).toBe(false)
    }
    expect(parseSemver('1.2.3-rc.1+build.7')).toEqual({ major: 1, minor: 2, patch: 3, prerelease: ['rc', '1'], build: ['build', '7'] })
  })

  it('orders versions by SemVer precedence', () => {
    const ordered = ['1.0.0-alpha', '1.0.0-alpha.1', '1.0.0-alpha.beta', '1.0.0-beta', '1.0.0-beta.2', '1.0.0-beta.11', '1.0.0-rc.1', '1.0.0', '1.0.1', '1.1.0', '2.0.0']
    for (let i = 0; i < ordered.length - 1; i++) {
      expect(compareSemver(ordered[i], ordered[i + 1]), `${ordered[i]} < ${ordered[i + 1]}`).toBe(-1)
      expect(compareSemver(ordered[i + 1], ordered[i])).toBe(1)
    }
    expect(compareSemver('1.0.0+a', '1.0.0+b')).toBe(0)
    expect(() => compareSemver('1.0', '1.0.0')).toThrow()
  })

  it('the app and the backend carry the same SemVer version', () => {
    const root = join(__dirname, '../../../..')
    const app = JSON.parse(readFileSync(join(root, 'apps/desktop/package.json'), 'utf8')).version
    const init = readFileSync(join(root, 'backend/set_pronto/__init__.py'), 'utf8').match(/__version__ = "(.+)"/)?.[1]
    const pyproject = readFileSync(join(root, 'backend/pyproject.toml'), 'utf8').match(/^version = "(.+)"$/m)?.[1]
    expect(isSemver(app)).toBe(true)
    expect({ init, pyproject }).toEqual({ init: app, pyproject: app })
  })
})
