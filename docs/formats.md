# Preview format matrix

JPG, PNG, GIF, BMP, TIFF, WebP and HEIC samples are also decoded by the packaged app's self-test.

Copying never depends on preview support. Every readable file is copied as opaque bytes.

| Format | Preview | Checked |
| --- | --- | --- |
| JPEG, PNG, GIF (first frame), BMP, TIFF, WebP | Pillow, EXIF orientation applied | Automated tests (JPEG orientation; the others decode) |
| HEIC / HEIF | `pillow-heif`, included in the build | Automated test and packaged self-test with a generated sample; not yet checked with a real iPhone photo |
| SVG | Sanitised (no scripts, DTDs or external references), then rendered | Automated tests |
| AVIF | If the installed Pillow supports it | Not tested |
| DNG and camera RAW | Not included; a message is shown | Automated test |
| MP4 (H.264) | Qt Multimedia, painted by the app | Automated check with a Windows sample clip, where present |
| iPhone MOV | Same | Manual check: a few small clips from one iPhone showed in portrait and played in full view |
| MP4 AAC audio, other MOV variants, M4V, AVI, MKV, WebM, WMV, 3GP, MPEG/TS | Attempted with Qt's bundled FFmpeg backend | Not tested |
| DRM-protected, damaged or unknown codecs | Error message shown | Not tested |

Video preview copies the whole file to a temporary cache first (needed for seeking). Older cached previews are
removed above about 1 GB, and the cache is cleared when the app starts and closes. Image decoding runs on a background thread, not in a separate isolated process.
