<div align="center">

<img src="docs/images/logo.png" alt="AWI Transfer logo" width="96">

# AWI Transfer

**Copy files from iPhone, Android phones, pendrives and memory cards to a Windows PC,
one file at a time, with verification and resume.**

[**Download for Windows**](https://github.com/Ajinvw/awi_transfer/releases/latest) ·
[Source code](https://github.com/Ajinvw/awi_transfer) ·
[SDK](docs/api.md) ·
[Report a problem](https://github.com/Ajinvw/awi_transfer/issues)

Open source under the **GNU GPL v3** · No telemetry · Copies stay under your control

</div>

## The problem

Dragging a large folder from a phone or drive can stop partway: a cable moves, the phone locks, or one file
fails, and you cannot tell what was copied. AWI Transfer copies each file separately, checks it, keeps a record,
and lets you resume. It then tells you what was copied, what failed and what could not be read.

## Features

- Browse iPhone photos and videos, Android shared storage, USB drives and memory cards.
- Each file is written to a temporary file, checked (size and SHA-256), and only then given its final name.
- Resume after cancel, disconnect or restart without recopying verified files.
- Existing files are not overwritten unless you choose it.
- Results window: "42 of 45 files copied", filters, retry per file, show in Explorer, CSV and JSON reports.
- Preview photos (including HEIC) and videos, with full-screen view.
- Save your own source folders, including phone folders such as `This PC\Apple iPhone\Internal Storage`.
- Black, blue and white dark theme, a light theme, and an animated transfer view.
- A reusable Python SDK, `awi_transfer`.

## Screenshots

Taken with the built-in simulated phone.

| Home | Browse and preview |
| --- | --- |
| ![Home page](docs/images/home.png) | ![Browsing with preview](docs/images/browse.png) |
| **Copying** | **Results** |
| ![Transfer in progress](docs/images/transfer.png) | ![Results window](docs/images/results.png) |

## Platforms and requirements

| | |
| --- | --- |
| Operating system | Windows 11 64-bit (developed and tested). Windows 10 version 1809 or later is expected to work but is **untested** |
| Processor | Intel or AMD x64. ARM is untested and not supported |
| Python | **Not needed** for the downloaded app |
| Disk space | About 200 MB for the app, plus room for your files |
| Phone | USB data cable; unlock the phone and approve it |
| iPhone | May need **Apple Devices** from the Microsoft Store |
| macOS / Linux | Not supported |

## Download

**Latest stable version: 1.0.0** (see [known limitations](#known-limitations))

> If the release links show nothing, no release has been published yet. Use **Build from source** below.

| What you want | Link |
| --- | --- |
| **App, installer** (recommended) | [Latest release](https://github.com/Ajinvw/awi_transfer/releases/latest) → `AWITransferSetup-<version>.exe` |
| **App, portable** (no install) | [Latest release](https://github.com/Ajinvw/awi_transfer/releases/latest) → `AWITransfer-<version>-portable.zip` |
| This version exactly | [v1.0.0](https://github.com/Ajinvw/awi_transfer/releases/tag/v1.0.0) · [installer](https://github.com/Ajinvw/awi_transfer/releases/download/v1.0.0/AWITransferSetup-1.0.0.exe) · [portable](https://github.com/Ajinvw/awi_transfer/releases/download/v1.0.0/AWITransfer-1.0.0-portable.zip) |
| Older versions | [All releases](https://github.com/Ajinvw/awi_transfer/releases) |
| **Source code** (for developers, not the app) | `git clone https://github.com/Ajinvw/awi_transfer.git`, or the "Source code" archives on a release |

GitHub's green **Code → Download ZIP** button gives you source code, not the program.

## Install

1. Download the installer and `SHA256SUMS.txt` from the same release.
2. Recommended: check the file. The two values must match.

   ```powershell
   Get-FileHash .\AWITransferSetup-1.0.0.exe -Algorithm SHA256
   ```

3. Run the installer. The app is **not code-signed**, so Windows SmartScreen may show "Windows protected your
   PC". Choose **More info → Run anyway** only if you downloaded it from this project's releases.

Portable ZIP: unzip it anywhere and run `AWITransfer.exe`.

Uninstalling keeps your copied files and your job history in `%LOCALAPPDATA%\AWI Transfer`.

## Getting started

1. Connect your phone or drive. Unlock a phone. On Android choose **File transfer**; on iPhone tap **Trust**.
2. Pick a storage on the left. Press **Refresh devices** (F5) if it is not listed.
3. Tick files or folders. **Check all shown** is in the list header.
4. Press **Add destination path** and, once, **Transfer settings → Save**.
5. Press **Start transfer**.

## Using the app

| Task | How |
| --- | --- |
| Preview | Select a photo or video. Videos up to 300 MB load automatically, except during a transfer. **Full view** shows it full screen |
| Filter or search | Use the boxes above the list. **Search subfolders** looks below the current folder; **Clear all** resets |
| Save a source location | **＋ Add source location**, or **★ Pin this folder** while browsing |
| Pause or cancel | Transfer monitor. Pause takes effect after the current file |
| Resume | **Unfinished jobs** tab |
| See results again | **Job history → Summary** |
| Existing files | Choose ask, skip, overwrite or keep both in **Transfer settings** |

Keyboard: F5 refresh · Ctrl+T start transfer · Ctrl+Shift+A check all shown · Ctrl+F filter · Space tick ·
Enter open folder · Backspace up · F1 help.

To try the app from source without any device: `.\run.cmd --demo`.

### How a file is copied

It is streamed in chunks to a temporary `.awipart` file while hashing, flushed to disk, size-checked, read back
and compared, then renamed to its final name and recorded. An interrupted file restarts from the beginning. The
check proves the destination holds the bytes the app received; it cannot prove the device sent the right ones.
"High assurance" mode reads the source twice. The read-back may be served from the Windows file cache.

## SDK

The same engine is the `awi_transfer` Python package (Python 3.12+). Reference: [docs/api.md](docs/api.md).
Writing your own source adapter: [docs/adapter-guide.md](docs/adapter-guide.md).

It is not published on PyPI. Install it from a clone:

```powershell
pip install ".[windows]"
```

### Example

```python
from pathlib import Path
from awi_transfer import TransferManager, TransferOptions

with TransferManager() as manager:
    devices = manager.discover_devices()  # phones and USB drives
    with manager.connect(devices[0].id) as device:
        root = device.list_roots()[0]
        folder = next(e for e in device.list_children(root) if e.is_directory)
        job = manager.create_job(
            source=folder,
            destination=Path(r"D:\PhoneBackup"),
            options=TransferOptions(collision_policy="skip"),
        )
        job.on_progress(lambda p: print(f"{p.done_files}/{p.total_files} {p.current_file}"))
        print(job.run().summary)
```

A runnable example that needs no device: [examples/basic_copy.py](examples/basic_copy.py).

The SDK is GPL-3.0-only. If you distribute a program that includes or imports it, you generally have to release
that program under GPL-compatible terms. Get advice for your case.

## Supported file formats

**Any readable file can be copied**, whatever its type. Preview is separate:

| Preview | Formats | Checked |
| --- | --- | --- |
| Photos | JPG, PNG, GIF (first frame), BMP, TIFF, WebP | Automated tests and packaged self-test |
| HEIC / HEIF | Yes | Generated samples only, **not yet a real iPhone photo** |
| SVG | Yes, with scripts and external links removed | Automated tests |
| Video | MP4 (H.264); iPhone MOV | A sample clip; a few clips from one iPhone |
| Other video (AVI, MKV, WMV, WebM, 3GP…) | Depends on the bundled decoder | **Untested** |
| Camera RAW | No preview | |

Details: [docs/formats.md](docs/formats.md).

## Known limitations

- **Not a full phone backup.** iPhone: only photos and videos that iOS shows to Windows; no app data, Files app or
  app File Sharing. Android: only shared storage visible in File Transfer mode.
- **Hardware testing is limited:** one iPhone has been browsed and has copied small files. **No Android phone and
  no physical pendrive has been tried.** Unplugging a real device mid-copy and very large files from a real phone
  are untested.
- iCloud-only photos may be missing completely, so the app cannot report them.
- The installer is unsigned and has not been tested on a clean Windows PC.
- Copying tens of thousands of tiny files is slow because each is flushed and recorded.
- English only. No screen-reader audit.

Full status: [docs/requirements-status.md](docs/requirements-status.md) and
[docs/supported-devices.md](docs/supported-devices.md).

## Troubleshooting

| Problem | Try |
| --- | --- |
| Phone not listed | Data cable, another USB port, unlock, F5 |
| iPhone shows no photos | Unlock it, tap Allow or Trust, keep it unlocked |
| iPhone size mismatch errors | Settings → Photos → Transfer to Mac or PC → **Keep Originals** |
| Pendrive not listed | Check that it opens in File Explorer; unlock it if encrypted |

More: [docs/troubleshooting.md](docs/troubleshooting.md).

## Privacy

The app has no accounts, telemetry, crash uploading or update check, and its code makes no network requests (not
yet confirmed by network monitoring). It keeps a local history that includes file names and device identifiers,
including a phone's serial number. Copied photos keep their metadata, **including GPS location**. Read
[PRIVACY.md](PRIVACY.md).

## Third-party software

Qt for Python (PySide6), FFmpeg, Pillow, pillow-heif with libheif, libde265 and x265, comtypes, Python and
others. Each keeps its own licence: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and
[docs/DEPENDENCY_AUDIT.md](docs/DEPENDENCY_AUDIT.md).

## Licence

Copyright © 2026 AWI Transfer.

The AWI Transfer application and SDK are **free and open-source software** under the
**GNU General Public License version 3 only** (GPL-3.0-only). See [LICENSE](LICENSE). In short:

- You may use it for any purpose, **including commercial use**, study it, change it and share it.
- If you distribute it or a modified version, you must keep it under GPL-3.0, keep the notices, mark your
  changes and provide the corresponding source code.
- It comes with **no warranty**.

**Commercial licensing:** commercial use needs no extra permission under the GPL. An organisation that needs
*different* terms for AWI Transfer's own code (for example, for closed-source software) can ask the copyright
holder at **vwajin@gmail.com**. No such licence is promised. It could not cover third-party components, which
keep their own licences; the bundled x265 library is GPL.

HEVC (used by HEIC photos and many phone videos) can be covered by patents, which the software licences do not
necessarily grant. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

See also [TERMS_OF_USE.md](TERMS_OF_USE.md) and [DISCLAIMER.md](DISCLAIMER.md).

## Build from source

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
```

```powershell
.\run.cmd
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Building the executable: [packaging/README.md](packaging/README.md). Publishing a release:
[docs/RELEASING.md](docs/RELEASING.md).

## Contributing, security and contact

- [CONTRIBUTING.md](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md)
- Security problems: **do not open a public issue**; see [SECURITY.md](SECURITY.md).
- Contact: **https://ajinvw.com/**
