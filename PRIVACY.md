# Privacy policy — AWI Transfer desktop app and SDK

Version 1.0.0 · Last updated 2026-11-27 · Contact: **vwajin@gmail.com**

This describes what the code in this repository does. It is based on reading the source code. **No network
traffic capture was performed**, so see "Not yet verified" below.

## Summary

- Your files are processed on your own PC.
- The app's code does not upload files, file names or identifiers, and contains no telemetry, analytics,
  advertising, accounts, crash-report upload or update check. It makes no network requests of its own.
- The AWI Transfer project **receives nothing from the app**.
- The app does keep records on your PC, described below.

## What the app processes locally

| Data | Why |
| --- | --- |
| Files you browse, preview or copy | To show and copy them |
| File and folder names, paths, sizes, dates | Listing, copying, verification, resume |
| SHA-256 checksums | To verify copies |
| Device name, maker, model | To show devices and match jobs. A device name may contain a person's name |
| Hardware identifiers | To make sure a resumed job is for the same device: a phone's **serial number** (or Windows device ID), a USB drive's **volume serial number and capacity**, or a hash of a folder path |
| List of drives and portable devices | Re-read every few seconds while the app is open |

## What is stored, where, and for how long

Everything below is in `%LOCALAPPDATA%\AWI Transfer` (or the folder given with `--data-dir`; demo mode uses a
`demo` sub-folder). **It is not encrypted** and is readable by your Windows account and administrators.

| Item | Contains | Kept until |
| --- | --- | --- |
| `jobs.sqlite3` (and `-wal`, `-shm`) | Job history: device details and identifier above, source and destination paths, every file name, sizes, dates, checksums, errors; settings; saved source locations | You remove jobs, or delete the folder. **No automatic expiry** |
| `reports\` | One JSON report per run: device name, maker, model, destination, file list, errors | You remove the job |
| `logs\` | Technical messages that **can include paths and file names** | Rotated daily; old files removed after the "Keep logs" setting (default 14 days) |
| Job event entries inside the database | Progress and error messages, with file names | Same setting, applied at start-up |
| `preview-cache\` | **Temporary copies of photos and videos you preview** | Cleared when the app starts and closes; trimmed above about 1 GB. **If the app crashes, copies stay until the next start** |
| `locks\` | Empty-content lock files named by hashes | Not removed automatically |

Outside that folder: your copied files in the destination you choose; temporary `.awipart` files there during a
copy (removed after cancel or failure; after a crash, on the next start or resume); and reports or diagnostics
you export yourself.

**Removing data:** *Job history → Remove from history* removes a job's records and automatic report (copied files
stay). *Settings → Clear logs* and *Clear preview cache* do what they say. Removed database rows may remain
physically inside the database file until the space is reused. To remove everything, close the app and delete
`%LOCALAPPDATA%\AWI Transfer`. **Uninstalling does not delete it.**

## Photo and video metadata (EXIF, GPS)

Copies are byte-for-byte. **All embedded metadata, including GPS location, camera details and capture time, stays
in the copied files.** The app does not remove or edit it. Photo preview shows the camera make, model and date
when present; it does not display GPS values. Source files are never modified.

## Sharing with third parties

The app shares nothing by itself. Data leaves the app only through your own actions or other software:

- **Diagnostics export** writes a ZIP on your PC after showing its contents. Nothing is sent. Redaction removes
  common paths, names and identifiers using patterns and **may miss some**; read it before sharing.
- **Copy path** puts a path on the Windows clipboard, which Windows may keep or sync if you enabled that.
- **View in Explorer** opens Windows File Explorer.
- Your destination may be a synced or network folder (for example a cloud drive); that service then receives the
  files under its own policy.
- Windows, device drivers, antivirus, Apple's software and backup tools act under their own policies.
- **Downloading from GitHub**, opening issues or emailing us gives data to GitHub or the email providers, such as
  your IP address and account details, under their policies.

If you email vwajin@gmail.com or report a problem, we receive what you send, and use it to respond.

## Network components

The packaged app includes networking libraries (Qt Network, OpenSSL) because other bundled components depend on
them, and the bundled FFmpeg is built with network support. The app's code uses none of them to connect: media
preview opens only local files, and SVG preview strips external links.

## Security practices

Devices are opened for reading only; names from devices are sanitised; phone content is never run; SVG is
sanitised. Builds are not code-signed, local data is not encrypted, and no independent security audit has been
done. See [SECURITY.md](SECURITY.md).

## Your choices and rights

Because the data stays on your PC, you can view, export or delete it yourself as above. For personal data you send
to us (email or issues), you may ask to see, correct or delete it by writing to **vwajin@gmail.com**. You may
have further rights under the law where you live.

If you use AWI Transfer to handle **other people's** data, for example in an organisation, you are responsible
for your own legal duties.

## India: Digital Personal Data Protection Act, 2023

The app itself sends the project no personal data. The project may handle personal data you send by email or
GitHub. The DPDP Act's main duties (notice, consent, security, breach reporting, individuals' rights) are
reported to start 18 months after the DPDP Rules were notified in November 2025, around **13 May 2027**. This was
checked on 2026-11-27 against **secondary sources only**; confirm against the official Gazette. We will review
this policy before then. This is not a statement of compliance.

## Not yet verified (confirm before relying on this policy)

1. No network monitoring has confirmed that the packaged app, including third-party libraries, opens no
   connections.
2. Windows' own behaviour when decoding video or talking to a device was not examined.
3. DPDP dates and any later amendment: check the Gazette. Get advice on whether the Act applies to you.
4. Diagnostics redaction has only been tested with sample text.

## Changes

Updates are committed to this repository with a new date, and noted in [CHANGELOG.md](CHANGELOG.md).
