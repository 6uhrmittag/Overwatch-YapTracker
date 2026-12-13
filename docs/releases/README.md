# Releases

Every merge to `main` publishes a test version (pre-release); a stable release is a tested one
promoted by Marv (CLAUDE.md → Release policy, workflow "Promote pre-release to stable"). The
files here are draft notes for stable releases.

## After each release: report Defender's false positive (#738)

Until YapTracker.exe is code-signed (SignPath, follow-up of #44), Defender's machine learning
can flag a new build as malware. For every stable release, and every test version you install:

1. Open https://www.microsoft.com/wdsi/filesubmission → **Software developer**.
2. Submit `YapTracker.exe` (from the zip) and `YapTracker-<version>-setup.exe`, each as
   **Incorrectly detected as malware/malicious**.
3. Paste the release's URL (`https://github.com/6uhrmittag/Overwatch-YapTracker/releases/tag/v<version>`)
   and the file's SHA-256: both are at the end of the release notes ("SHA-256:") and in the
   build job's summary.

The build already does what it can (#738): a version resource on YapTracker.exe, no UPX, and
PyInstaller's bootloader compiled in CI instead of the prebuilt one; CI fails when one of them
is missing (`packaging/exe_meta.py`, the bootloader step in `ci.yml`).
