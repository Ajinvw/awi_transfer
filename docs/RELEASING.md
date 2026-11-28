# Releasing

## Versions

Semantic Versioning: `vMAJOR.MINOR.PATCH`. `v1.0.1` fixes bugs, `v1.1.0` adds features, `v2.0.0` breaks the SDK
API. The version lives in **one place**: `__version__` in `src/awi_transfer/__init__.py`. Also update
`pyproject.toml` to match (a test in the workflow checks both) and add a `CHANGELOG.md` section
`## [x.y.z] - date`.

## Automatic release (recommended)

1. Merge your changes; confirm the **CI** workflow is green.
2. Tag and push:

   ```powershell
   git tag -a v1.0.0 -m "AWI Transfer 1.0.0"
   ```

   ```powershell
   git push origin v1.0.0
   ```

3. The **Release** workflow checks the tag against the version, runs the code check, tests and release checks,
   builds, self-tests the packaged app, downloads third-party source, and creates a **draft** release with:
   installer, portable ZIP, `SHA256SUMS.txt`, third-party source archives, `SOURCE.md`, licence, third-party
   notices and release notes.
4. **Nothing is public yet.** Download the draft's installer, check it on a real PC (below), edit the notes, then
   press **Publish release**. If any step fails, no release is created.

> The workflow has **not been run yet**. Treat the first run as a test: use a private repository first, if you can.
> GitHub's build machines run Windows Server, which may lack the Windows phone interface, so the workflow tells the
> packaged self-test not to require it. **Phone support must be checked on a real Windows PC.**

## Checks before pressing Publish

- [ ] Install on a **clean Windows PC or virtual machine** without Python; start the app.
- [ ] Copy from a real iPhone, an Android phone and a pendrive; compare a few files.
- [ ] Preview a real HEIC photo, a JPG, a PNG and a video.
- [ ] Verify one file against `SHA256SUMS.txt`.
- [ ] The source archives and `SOURCE.md` are attached.
- [ ] Open points in `docs/DEPENDENCY_AUDIT.md` are resolved (x265 version wording, patents).
- [ ] Release notes list the known issues.

## Manual release

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File packaging\fetch_sources.ps1 -OutputFolder dist\sources
```

`-ExecutionPolicy Bypass` affects only that run. Read the scripts first. Upload the installer, ZIP,
`SHA256SUMS.txt`, **everything in `dist\sources`**, `LICENSE` and `THIRD_PARTY_NOTICES.md` to a GitHub Release.
Do not upload executables without the source archives. Never commit them to the repository.

## Signing

Builds are unsigned. With a code-signing certificate installed, set `AWI_SIGN_THUMBPRINT` for `build.ps1`. In CI,
use GitHub encrypted secrets or a cloud signing service; never commit a certificate or password.

## Repository settings (once)

- Protect `main`: require pull requests and the CI check.
- Settings → Code security: enable private vulnerability reporting, secret scanning, push protection and
  Dependabot alerts.
- Settings → Actions: default workflow permission **Read**.
- For stronger supply-chain safety, pin the actions in `.github/workflows` to commit hashes.
