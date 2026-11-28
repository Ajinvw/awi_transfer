# Requirement status (1.0.0)

FR-058: licence, notices, contribution guide, security contact and release workflow are prepared; the repository
is not yet published. The "AWI Digital | requirements v1.0" document itself is not part of the public repository.

## 0.5.0: results window, unfinished jobs tab, HEIC

- Results window: copied-of-total headline, outcome filters, search, per-row retry, Explorer and details.
  "Explorer" was tested for the command it issues, not by watching a File Explorer window open.
- Selective retry added to the SDK: `retry_failed(item_ids)`. Running the job also processes anything else
  still pending in it.
- Unfinished jobs moved from the home page to their own tab, selected at start-up when it is not empty
  (journey step 3.1(1)).
- HEIC preview included by project-owner decision. Open before public distribution: add the LGPL 3.0 text,
  publish complete corresponding source, and review HEVC patent exposure.

## 0.4.0: layout and preview

- One-click **Start transfer** replaces the setup wizard. The plan is shown while copying (Job log) instead of
  being reviewed before starting. This changes journey step 3.1(7); the low-space block (FR-015) still asks first.
- Videos load automatically up to a size limit; video frames are drawn by the app; full-screen viewer for
  photos and videos. Sound output and the volume slider have not been checked by ear.

## 0.3.0: first real phone

An iPhone was browsed and a few files copied and verified (see supported-devices.md). For the iPhone only,
this covers part of FR-001 to FR-004, FR-006, FR-008 and FR-039. The 🟡 marks below stay until the full device
checklist passes. Also new: named source locations (Windows folder window, pasted address, or pinned folder);
the folder window itself has not been clicked through by an automated test.

## Additions in 0.2.0 (beyond the v1.0 specification)

| Feature | Status |
| --- | --- |
| Pendrive / USB drive / memory card to PC | ✅ with stand-in and `subst` drives; 🟡 no physical drive tested |
| Black, blue and white dark theme (default) and light theme | ✅ screens checked |
| Animated transfer view; can be switched off | ✅ runs only while copying or celebrating completion |
| Windows exe, installer and portable ZIP | ✅ built, installed, self-tested and uninstalled on the development PC |

Against *AWI Transfer Detailed Product & Technical Requirements* v1.0.

**Legend:** ✅ implemented and tested with the simulated device · 🟡 implemented, needs hardware or further
verification · ❌ not done

| ID | Status | Note |
| --- | --- | --- |
| FR-001 to FR-006 | 🟡 | Discovery, classification, guidance, refresh, multiple devices, labelled roots. WPD side untested on phones |
| FR-007 to FR-009 | ✅ | Lazy listing, metadata with unknowns, recursive multi-select. A child of a checked folder cannot be unchecked |
| FR-010 | ✅ | Name search (folder or subfolders), type, size and date filters; results capped at 5000 |
| FR-011 | ✅ | List and grid, lazy thumbnails for visible images up to 20 MB |
| FR-012 to FR-016 | ✅ | Relative paths, destination validation, plan preview, space block, collision policies (default Ask) |
| FR-017 to FR-032 | ✅ | Engine, verification, retry, journal, resume, pause/cancel, reservations, hostile names |
| FR-033, FR-034 | ✅ | Separate counts; CSV and JSON reports |
| FR-035 | ✅ | Compare destination (read-only) |
| FR-036 to FR-039 | 🟡 | Browse and copy tried on one iPhone; Android (FR-036 to FR-038) never tried |
| FR-040 | ❌ | iPhone app File Sharing moved out of this release (feasibility not proven) |
| FR-041 | ✅ | Shown on the home screen, help and root description |
| FR-042 | ✅ | Explorer for phone roots and the local destination |
| FR-043 | 🟡 | Reported when an adapter flags it. WPD gives no cloud-only flag; see supported-devices.md |
| FR-044, FR-045 | ✅ | See formats.md |
| FR-046 | ✅ | SVG sanitiser tests |
| FR-047 | ❌ | No RAW decoder; files stay copyable and a message is shown |
| FR-048 | 🟡 | H.264 MP4 play and seek checked manually; no automated test or published test clip |
| FR-049 | 🟡 | Other containers untested |
| FR-050, FR-051 | 🟡 | Controls built; volume and full screen not manually exercised. Preview is read-only |
| FR-052, FR-053 | ✅ | Settings persist; log retention, cleanup, diagnostics export |
| FR-054 | 🟡 | The app contains no networking code; no network inspection performed |
| FR-055 | ✅ | Redacted diagnostics with preview |
| FR-056 | 🟡 | Installed copy passed its self-test with no Python on PATH, on the development PC; no clean-VM test |
| FR-057 | 🟡 | Installer and SHA-256 produced; **not signed** (no certificate) |
| FR-058 | 🟡 | Source, licence, notices, guides present; repository not published; security contact needed |
| FR-059 | 🟡 | Shortcuts and accessible names; no keyboard-only or screen-reader audit |
| FR-060 | 🟡 | GUI strings are in `strings_en.json`; SDK error messages are English in code |

## Phases and tests

| Item | Status |
| --- | --- |
| Phase 0, physical access proof | 🟡 one iPhone browsed and copied; no Android; disconnect and large files untried |
| Phases 1 and 2, SDK and engine | ✅ except mypy/Ruff runs and a CI run |
| Phases 3 and 4, device adapters | 🟡 |
| Phase 5, GUI | ✅ with the simulated device |
| Phase 6, installer and release | 🟡 unsigned installer; no public release, clean-VM or licence review |
| Phase 7, maintenance | ❌ |
| 10,000 nested small files; 3 GB file | ✅ one-off run on 2026-11-26/27: all verified, under 4 MB peak Python memory |
| Forced crash at 1 / 50 / 99 % | ✅ simulated (not an OS-level process kill) |
| 12-hour stability, physical disconnects, installer tests | ❌ |
| SBOM | ✅ generated into the build |
| Release dependency vulnerability scan | ❌ |

## Known issue

On 2026-11-27 `test_many_small_files` (2,000 files) failed once. The failing file and error were not captured,
and it did not recur in 6 isolated or 11 full-suite runs. A likely but **unconfirmed** cause is another Windows
program briefly holding a new file during the final rename; the rename now waits and retries. The test now
prints the error details if it fails again.

## Decisions taken (section 11.1) — please confirm

- Windows 11 x64 primary; Windows 10 best-effort.
- Licence: GPL-3.0-only, chosen by the project owner on 2026-11-27 (replaces the earlier MIT proposal).
- iPhone File Sharing: after this release.
- Codecs: use what ships with PySide6; **review before distributing**.
- HEIC preview included in the packaged build; the build is then under GPL terms.
- Default folder: `AWI Transfer/{device}/{date}_{time}/{root}`.
- Continue-on-error is configurable. Disk full and disconnect always stop the job.
- "Quick" verification mode omitted, as the specification suggests.
