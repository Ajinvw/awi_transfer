# Building the standalone app and installer

Needs Windows 10/11 x64, Python 3.14, the project `.venv` with `requirements-lock.txt` installed, and for the
installer [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

`-ExecutionPolicy Bypass` applies to that one run only; the PC's policy is not changed. Read the script first.

It runs the tests, makes the icon and Windows version information, builds the app with PyInstaller (one folder,
so the LGPL libraries stay replaceable), writes the SBOM and licence folder, self-tests the packaged exe, then
writes to `dist\`:

- `AWITransferSetup-<version>.exe`
- `AWITransfer-<version>-portable.zip`
- `SHA256SUMS.txt`
- `AWITransfer\` with `sbom.cdx.json` and `licenses\`

The version comes from `__version__` in `src/awi_transfer/__init__.py`.

Check any installation (set `AWI_SELFTEST_VIDEO` to an MP4 to include playback):

```powershell
Start-Process .\dist\AWITransfer\AWITransfer.exe -ArgumentList '--self-test', "$env:TEMP\awi-selftest.json" -Wait
```

- `fetch_sources.ps1` downloads the GPL/LGPL source archives to publish with a release.
- Signing runs only when `AWI_SIGN_THUMBPRINT` is set and `signtool` is on `PATH`.
- `-ExcludeHeif` builds without HEIC preview.
- The SBOM lists everything in the build environment, including development packages.

Releasing: [../docs/RELEASING.md](../docs/RELEASING.md).
