# Changelog

Versions follow [Semantic Versioning](https://semver.org/): MAJOR for breaking SDK changes, MINOR for new
features, PATCH for fixes. Versions before 1.0.0 were private development builds and were never published.

## [1.0.0] - 2026-11-27

First public release.

### Added
- `awi_transfer` SDK: planning, verified per-file copying, retry, checkpoint and resume, reports, adapter plugins.
- Sources: Android shared storage and iPhone photos/videos (Windows Portable Devices), USB drives and memory
  cards, saved Windows and phone folders.
- Windows app: browser with search and filters, photo (including HEIC) and video preview with full view, one-click
  Start transfer, animated monitor, results window with per-file retry, job history, Unfinished jobs, dark and light
  themes.
- Installer, portable ZIP and checksums.

### Changed
- Licensed under GPL-3.0-only.
- The packaged app no longer includes unused Qt Virtual Keyboard, Quick, QML and PDF components.

### Known issues
- Only one iPhone tried, with small files. No Android phone or physical pendrive tried.
- HEIC preview not yet checked with a real iPhone photo.
- Installer unsigned and not tested on a clean Windows PC; Windows 10 untested.
- iCloud-only photos may be missing without any message.
- No iPhone app File Sharing, no camera RAW preview.
- One 2,000-file automated test failed once on 2026-11-27 and did not recur; the final rename now retries.
- Pause takes effect only after the current file.
