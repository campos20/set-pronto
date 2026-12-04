import { useQuery } from '@tanstack/react-query'
import type { AppInfo } from '../../../../shared/types'
import { parseSemver } from '../../../../shared/semver'

/** The running app's version and platform (fixed for the session). */
export function useAppInfo(): AppInfo | undefined {
  return useQuery({ queryKey: ['app-info'], queryFn: () => window.setPronto.getAppInfo(), staleTime: Infinity }).data
}

/** "Pre-release" for versions like 1.2.0-rc.1 (SemVer pre-release identifiers). */
export const isPrerelease = (version: string): boolean => (parseSemver(version)?.prerelease.length ?? 0) > 0
