# Dependency and licence audit

Audit date: 2026-11-27. Versions are those in `requirements-lock.txt`, read from the installed packages on the
build PC. "Compatible" means: can this be distributed together with GPL-3.0-only code? It is an engineering
assessment, **not a legal opinion**.

## Python packages in the executable

| Package | Version | Licence (declared) | Purpose | Bundled | Compatible | Obligations |
| --- | --- | --- | --- | --- | --- | --- |
| PySide6 (meta package) | 6.12.0 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | GUI | via the two below | Yes (LGPL-3.0) | Notices, licence text, replaceable libraries, source access |
| PySide6_Essentials | 6.12.0 | same | Qt core, GUI, widgets | Yes | Yes | same |
| PySide6_Addons | 6.12.0 | same | Multimedia, SVG | Yes (used parts) | Yes | same; GPL-only modules must be checked |
| shiboken6 | 6.12.0 | same | Python/Qt bridge | Yes | Yes | same |
| Pillow | 13.0.0 | MIT-CMU | Image preview | Yes | Yes | Keep notices, including its built-in libraries |
| pillow-heif | 1.9.0 | BSD-3-Clause (source); wheel states GPLv2 | HEIC preview | Yes | Yes, **if x265 allows GPLv3** (see below) | GPL source and notices |
| comtypes | 1.5.0 | MIT | Windows phone interface | Yes | Yes | Keep notice |

## Native libraries in the executable

| Library | Version | Licence | Came with | Compatible | Obligations |
| --- | --- | --- | --- | --- | --- |
| Qt 6 | 6.12.0 | LGPL-3.0 (option used) | PySide6 | Yes | As PySide6 |
| FFmpeg (avcodec, avformat, avutil, swscale, swresample) | n9.0.1 | LGPL-2.1+ (checked with `avutil_license()`) | PySide6 | Yes | Notice, licence, source |
| libheif | 1.23.7 | LGPL-3.0 | pillow-heif | Yes | Notice, licence, source |
| libde265 | 1.1.3 | LGPL-3.0 | pillow-heif | Yes | Notice, licence, source |
| x265 | 4.3 | GPLv2 (+ "or later" per headers) | pillow-heif | **Needs confirmation** | Source, GPL text; patents |
| libgcc, libstdc++, libwinpthread | — | GPL-3.0 + runtime exception; MIT/BSD | pillow-heif | Yes | Notices |
| CPython | 3.14.0 | PSF-2.0 | Python | Yes | Notice |
| OpenSSL (libssl, libcrypto) | 3.0.18 (Python); Qt's copy not checked | Apache-2.0 | Python, Qt | Yes with GPLv3 | Notice, licence |
| SQLite | 3.50.4 | Public domain | Python | Yes | None |
| libffi | — | MIT | Python | Yes | Notice |
| opengl32sw (Mesa) | — | MIT and others | PySide6 | Yes | Notices |
| MSVC runtime | — | Microsoft terms | Python, PySide6 | Normally allowed as a system library or redistributable | Do not modify |

## Installed but not in the executable

| Package | Version | Licence | Purpose |
| --- | --- | --- | --- |
| PySide6_WebEngine, PySide6_Pdf | 6.12.0.140 | LGPL-3.0 / GPL | Pulled in by the PySide6 meta package; unused and not bundled |
| PyInstaller | 6.22.3 | GPL-2.0+ with bootloader exception | Build. **Only its bootloader and runtime hooks are in the app** |
| pyinstaller-hooks-contrib | 2026.10 | Apache-2.0 / GPL-2.0 | Build; runtime hooks (Apache-2.0) may be included |
| altgraph, pefile, pywin32-ctypes, setuptools, packaging | 0.17.5, 2024.8.26, 0.2.3, 84.2.1, 26.4 | MIT, MIT, BSD-3, MIT, Apache/BSD | Build |
| pytest, pluggy, iniconfig, Pygments, colorama | 9.2.0, 1.7.0, 2.3.1, 2.21.0, 0.4.6 | MIT, MIT, MIT, BSD, BSD | Tests |
| pip | 25.2 | MIT | Installing |
| Inno Setup (separate program) | 6.7.3 | Inno Setup licence | Builds the installer; its setup code is in the installer. **Check its current terms for your situation** |
| ruff, pip-audit | in `.venv-tools` | MIT, Apache-2.0 | Release checks only |

## Findings

1. **Licence choice resolves the main conflict.** The first proposal, PolyForm Noncommercial, could not be
   combined with GPL components: the GPL does not allow an added "non-commercial only" restriction. The project
   owner chose GPL-3.0.
2. **x265 version wording — confirm before release.** The pillow-heif wheel says "GPLv2". GPL **version 2 only**
   is not compatible with GPL-3.0. x265's source file headers are reported to say "version 2 or later", which is
   compatible, but x265's licensing FAQ names only version 2, and this audit did **not** open the source files.
   Confirm in the x265 4.3 headers. Alternative if it cannot be confirmed: build without HEIC
   (`build.ps1 -ExcludeHeif`), or decode HEIC with the codec built into Windows (needs new code).
3. **Qt Virtual Keyboard** (GPL/commercial only) was in earlier builds and is now excluded, with unused Qt Quick,
   QML and PDF.
4. **Corresponding source.** Distributing the executable requires offering source for the GPL and LGPL parts.
   The workflow attaches four archives and `SOURCE.md`. The download addresses have **not been run yet**, and
   whether linking is enough for Qt and FFmpeg should be confirmed.
5. **pillow-heif wheel build.** Exact corresponding source for the libraries in the wheel includes pillow-heif's
   own build scripts and any patches (the loaded x265 reports `4.3+1-e9b8812`).
6. **Patents** for HEVC are outside these licences and unresolved.
7. **Licence files.** Collected automatically; a person should check the `licenses` folder for completeness
   (Qt and Mesa third-party notices are referenced by link, not copied).

## Vulnerability scan

`pip-audit -r requirements-lock.txt --no-deps --disable-pip` on 2026-11-27: **no known vulnerabilities found**.
This covers Python packages by version only. It does **not** check the native libraries inside them (Qt, FFmpeg,
libheif, libde265, x265, OpenSSL, image libraries) or Python itself. Review those separately and keep them
current, especially the media decoders, which read files from devices.
