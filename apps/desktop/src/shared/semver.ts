// Semantic Versioning 2.0.0 (https://semver.org). The app version lives in apps/desktop/package.json;
// scripts/set-version.mjs copies it to the backend, and release tags are v<version>.

// The regular expression recommended by semver.org (no leading zeros, optional pre-release and build).
export const SEMVER_RE =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$/

export type SemVer = { major: number; minor: number; patch: number; prerelease: string[]; build: string[] }

export function parseSemver(version: string): SemVer | null {
  const m = SEMVER_RE.exec(version.trim())
  if (!m) return null
  return {
    major: Number(m[1]),
    minor: Number(m[2]),
    patch: Number(m[3]),
    prerelease: m[4] ? m[4].split('.') : [],
    build: m[5] ? m[5].split('.') : []
  }
}

export const isSemver = (version: string): boolean => parseSemver(version) !== null

/** Precedence per SemVer §11: -1, 0 or 1 (build metadata is ignored). Throws on invalid versions. */
export function compareSemver(a: string, b: string): number {
  const x = parseSemver(a)
  const y = parseSemver(b)
  if (!x || !y) throw new Error(`not a SemVer version: ${!x ? a : b}`)
  for (const k of ['major', 'minor', 'patch'] as const) {
    if (x[k] !== y[k]) return x[k] < y[k] ? -1 : 1
  }
  // A pre-release ranks below the release itself.
  if (!x.prerelease.length && !y.prerelease.length) return 0
  if (!x.prerelease.length) return 1
  if (!y.prerelease.length) return -1
  for (let i = 0; i < Math.max(x.prerelease.length, y.prerelease.length); i++) {
    const p = x.prerelease[i]
    const q = y.prerelease[i]
    if (p === undefined) return -1
    if (q === undefined) return 1
    if (p === q) continue
    const pn = /^\d+$/.test(p)
    const qn = /^\d+$/.test(q)
    if (pn && qn) return Number(p) < Number(q) ? -1 : 1
    if (pn !== qn) return pn ? -1 : 1 // numeric identifiers rank lower
    return p < q ? -1 : 1
  }
  return 0
}
