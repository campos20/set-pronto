// electron-builder configuration. Signing is env-gated so unsigned developer builds keep working:
//   macOS:   set CSC_LINK + CSC_KEY_PASSWORD (Developer ID cert) and APPLE_ID / APPLE_APP_SPECIFIC_PASSWORD /
//            APPLE_TEAM_ID to sign and notarize. Without them the app is ad-hoc signed (required on arm64).
//   Windows: set WIN_CSC_LINK + WIN_CSC_KEY_PASSWORD to sign the installer.
const hasMacCert = Boolean(process.env.CSC_LINK || process.env.CSC_NAME)
const canNotarize = hasMacCert && Boolean(process.env.APPLE_TEAM_ID)

/** @type {import('electron-builder').Configuration} */
module.exports = {
  appId: 'io.github.campos20.setpronto',
  productName: 'Set Pronto',
  icon: 'build/icon.png',
  copyright: 'GPL-3.0-only',
  directories: { output: 'release', buildResources: 'build' },
  files: ['out/**/*', 'package.json'],
  asar: true,
  electronLanguages: ['en', 'pt_BR', 'pt_PT'],
  extraResources: [
    { from: 'resources/backend', to: 'backend' },
    { from: 'resources/bin', to: 'bin', filter: ['**/*', '!.manifest.json'] },
    { from: 'resources/THIRD_PARTY_NOTICES.md', to: 'THIRD_PARTY_NOTICES.md' },
    { from: 'build/icon.png', to: 'icon.png' }, // window icon on Windows/Linux, About panel
    { from: '../../LICENSE', to: 'LICENSE' }
  ],
  // No spaces: GitHub renames them to dots on upload ("Set.Pronto-…"), so a re-run could not find and
  // replace the mac zip's blockmap (422 already_exists), and electron-updater looks for
  // "<zip name>.blockmap" next to the zip.
  artifactName: 'Set-Pronto-${version}-${os}-${arch}.${ext}',
  mac: {
    target: ['dmg', 'zip'], // zip is what electron-updater uses on macOS
    category: 'public.app-category.music',
    // PyTorch 2.15 and ONNX Runtime 1.32 only ship macOS 14+ builds (ONNX Runtime crashes on load on
    // macOS 13). Declaring it makes macOS refuse to open the app with a clear message instead.
    minimumSystemVersion: '14.0',
    identity: hasMacCert ? undefined : '-',
    hardenedRuntime: hasMacCert,
    notarize: canNotarize
  },
  dmg: { writeUpdateInfo: false },
  win: { target: ['nsis'] },
  nsis: { oneClick: true, perMachine: false, deleteAppDataOnUninstall: false },
  linux: {
    target: ['AppImage', 'deb'],
    category: 'Audio',
    maintainer: 'Set Pronto contributors',
    synopsis: 'Prepare backing tracks for live shows'
  },
  publish: [{ provider: 'github', owner: 'campos20', repo: 'set-pronto', releaseType: 'draft' }]
}
