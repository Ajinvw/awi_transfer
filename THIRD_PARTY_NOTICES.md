# Third-party notices

AWI Transfer's own code is GPL-3.0-only (see `LICENSE`). **That licence does not replace the licences of the
components below.** Their copyright notices and licences are unchanged. In a packaged build their licence files
are in the `licenses` folder. This is an engineering record, not legal advice.

## Components in the Windows build

| Component | Version | Licence | Licence text in `licenses` |
| --- | --- | --- | --- |
| Python (CPython) runtime and standard library | 3.14.0 | PSF License; includes further notices | `Python-LICENSE.txt` |
| Qt libraries and plugins | 6.12.0 | Used under LGPL-3.0 | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| PySide6 (Essentials, Addons) and shiboken6 | 6.12.0 | LGPL-3.0-only (option chosen from LGPL / GPL) | same, plus the wheel files |
| FFmpeg libraries, as shipped with Qt Multimedia | build n9.0.1 | LGPL-2.1-or-later (reported by the library; built without GPL parts) | `LGPL-2.1.txt` |
| pillow-heif | 1.9.0 | Source BSD-3-Clause; **Windows wheel GPLv2** by its own statement | `pillow_heif-*` |
| libheif (inside pillow-heif) | 1.23.7 | LGPL-3.0 | `LGPL-3.0.txt` |
| libde265 (inside pillow-heif) | 1.1.3 | LGPL-3.0 | `LGPL-3.0.txt` |
| x265 (inside pillow-heif) | 4.3 | GPL version 2; source headers are reported to allow "or later" | `GPL-2.0.txt`, `GPL-3.0.txt` |
| MinGW-w64 runtime (inside pillow-heif) | not stated | GPL-3.0 with GCC Runtime Library Exception; MIT/BSD (winpthreads) | `pillow_heif-*` |
| Pillow, with the image libraries built into it (libjpeg-turbo, zlib-ng, libtiff, libwebp, FreeType, Little CMS and others) | 13.0.0 | MIT-CMU; each library its own | `pillow-*` |
| comtypes | 1.5.0 | MIT | `comtypes-*` |
| OpenSSL (with Python and Qt) | 3.x (Python's is 3.0.18) | Apache-2.0 | `OpenSSL-Apache-2.0.txt` |
| SQLite | 3.50.4 | Public domain | — |
| libffi | with Python | MIT | `libffi-MIT.txt` |
| Mesa software OpenGL (`opengl32sw.dll`, with Qt) | with Qt | MIT and others | see Qt's third-party notices |
| Microsoft Visual C++ runtime DLLs | with Python and Qt | Microsoft redistributable terms | — |
| PyInstaller bootloader | 6.22.3 | GPL-2.0-or-later with an exception permitting distribution of built applications | `pyinstaller-*` |

Qt also contains third-party code with its own notices: https://doc.qt.io/qt-6/licenses-used-in-qt.html

Left out of the build on purpose: Qt Virtual Keyboard (offered only under GPL or commercial terms), Qt Quick,
Qt QML and Qt PDF. The app uses none of them.

## Source code (GPL and LGPL)

AWI Transfer's complete source, including the build scripts, is the tagged source of each release at
https://github.com/Ajinvw/awi_transfer.

The release workflow downloads source archives for pillow-heif, libheif, libde265 and x265 and attaches them to
the same release (`packaging/fetch_sources.ps1`). For Qt, PySide6, FFmpeg and the other components, see
`SOURCE.md`, attached to each release.

**Whoever distributes a build must keep that source available for as long as they offer the build.** If you
publish by hand, run `fetch_sources.ps1` and upload its output with the executables.

## Replacing the LGPL libraries

Qt, PySide6 and FFmpeg are separate DLL files inside the app folder (`_internal\PySide6`). You may replace them
with compatible modified versions. You can also rebuild the whole app from source with your own versions.
Nothing in this project restricts reverse engineering to debug such changes.

## Patents

HEVC, used by most HEIC photos and many phone videos, may be covered by patents in some countries. x265, libde265
and FFmpeg software licences do not necessarily grant those patent rights. Get advice before wide or commercial
distribution.

## Not redistributed

No Apple software or drivers are included. Phone support uses interfaces already in Windows, and iPhones may need
Apple's software installed separately by the user.
