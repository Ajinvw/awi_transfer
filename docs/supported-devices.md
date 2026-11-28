# Supported devices and access scope

## Tested phone matrix

**No phone has passed the full checklist yet.** Per the release gate, a phone family is "supported" only after the
exact model and OS combination passes a physical test. Until then all devices are unverified / best-effort.

| Phone | OS | Windows | Browse | Copy | Disconnect and resume | Result |
| --- | --- | --- | --- | --- | --- | --- |
| iPhone (model not recorded) | not recorded | 11 | ✅ | ✅ few files, up to 26 MB, standard and high assurance | not tried | Partial: steps 1–3 and a small copy |

On 2026-11-27, with a real iPhone on Windows 11: detection, the single *Internal Storage* root, its month
folders, file sizes and dates, finding items again by id, streaming copy with verification (also while browsing
from a second thread), and saved/pinned locations. Not tried: cable removal mid-copy, large (multi-GB) files,
a locked or untrusted phone, iCloud-optimised photos, any Android phone.

Version 0.2.0 failed to list **any** real phone: Windows returned device properties through a second COM
interface that the code did not handle. Fixed in 0.3.0, with a regression test.

On 2026-11-28 the same iPhone listed no HEIC files among 1,541 entries, so HEIC preview could not be tried with a
real photo. It may be converting photos for the PC ("Transfer to Mac or PC: Automatic"); not confirmed.

## Phase 0 checklist (do this first, per phone)

1. Connect, unlock and approve. The device appears with the correct type and state.
2. Storage roots appear (internal, and SD card where present).
3. Browse `DCIM`; names, sizes and dates match the phone.
4. Copy a small and a multi-gigabyte file; open both.
5. Pull the cable mid-file, reconnect, press Resume. Verified files are not recopied.
6. Repeat with the screen locked and with "Charging only"; the message must name the action needed.
7. Note whether the serial number stays the same after reconnecting (affects resume confirmation).

## Access scope

- **USB drives and memory cards:** removable drives, plus fixed drives that report a USB or SD connection.
  Read with your Windows permissions through the normal file system; files are opened read-only. Links and
  junctions are reported, never followed. `System Volume Information` and the Recycle Bin are not listed.
  Resume matches the volume serial number and capacity, so a changed drive letter is fine; a reformatted drive
  counts as a different device. Tested only with temporary folders and a virtual (`subst`) drive letter,
  **not a physical pendrive**.
- **Android:** MTP through Windows Portable Devices, in "File transfer" mode. Visible content varies by vendor,
  version and policy. App-private data is not accessible. ADB and USB debugging are not used.
- **iPhone / iPad:** the photo/media interface Windows exposes after "Trust This Computer"; Apple's driver
  (installed with the Apple Devices app) may be required. This is not a filesystem or backup tool.
  - Cloud-only (iCloud-optimised) originals may simply be **absent** from the listing. Windows gives no
    reliable flag for them, so AWI Transfer cannot count what it is never shown.
  - With "Transfer to Mac or PC: Automatic", iOS may convert media during transfer, which can cause size
    mismatches (reported as verification failures). Use "Keep Originals".
- **App File Sharing documents:** moved out of this release. It needs an Apple device-service implementation
  whose behaviour, licence and Windows binaries have not been validated (Phase 0).

Object ids are trusted only within one connection. On resume, each file is found again by its path and checked
against the recorded size and date. Duplicate names in one folder cannot be told apart by path, so if ids
change, such an item may be reported as changed.
