# SDK API

Import from `awi_transfer`. The package never imports Qt; Windows-only modules load only with the WPD adapter.

## TransferManager(data_dir=None, adapters=None)

With `adapters=None`, loads the Windows adapter plus `awi_transfer.adapters` entry points.

| Method | Purpose |
| --- | --- |
| `discover_devices()` | `list[DeviceDescriptor]` |
| `connect(device_id)` | `DeviceSession` (context manager) |
| `create_job(source, destination, options=None, session=None)` | `source` is a `SourceEntry`, `SourceRoot` or list of entries |
| `load_job(job_id, session=None)`, `list_jobs()`, `resumable_jobs()` | Job history |
| `recover_interrupted_jobs()` | Call at start-up after a crash |
| `delete_job(job_id)` | Removes history and partial files, never copied files |

## DeviceSession

`list_roots()`, `root_entry(root)`, `list_children(entry_or_root)`, `resolve("android://internal/DCIM")`,
`open_read(entry)`, `read_chunks(entry)`, `capabilities`, `connected`, `close()`.

## TransferJob

| Member | Purpose |
| --- | --- |
| `plan()` | Enumerate into the persistent manifest; returns `PlanSummary` |
| `run(confirm_identity=False)` | Start or resume (blocking); returns `TransferResult` |
| `pause()`, `resume()`, `cancel()` | Thread-safe. Pause takes effect between files |
| `retry_failed(item_ids=None)` | Queue failed, unavailable and changed items (all, or the given ones), then call `run()` |
| `attach(session)` | Bind a reconnected device (identity checked) |
| `collision_resolver` | `(item, path) -> CollisionPolicy`, used with `ASK` |
| `on_progress(cb)`, `events.subscribe(cb)` | Callbacks run on the job's thread |
| `manifest`, `state`, `progress`, `result()`, `summary()` | Inspection |
| `export_report(path)` | `.csv` or `.json` |
| `compare_destination(deep=True)` | Read-only check for missing or changed files |

`run()` raises only if the job cannot start (`JOB_BUSY`, `DEVICE_IDENTITY_MISMATCH`, `INSUFFICIENT_SPACE`,
destination errors). Disconnects, disk full and file failures are reported in the result.

## TransferOptions

`verify` ("standard" or "high"), `retry_count`, `retry_backoff`, `chunk_size`, `collision_policy`
("ask", "skip", "overwrite", "rename"), `preserve_timestamps`, `continue_on_error`,
`disconnect_threshold`, `allow_low_space`.

## States

Items: `PENDING → COPYING → VERIFYING → VERIFIED`, plus `RETRY_WAIT`, `INTERRUPTED`, `FAILED`, `SKIPPED`,
`UNAVAILABLE`, `NEEDS_RECHECK`.

Jobs: `PLANNING`, `READY`, `RUNNING`, `PAUSED`, `INTERRUPTED`, `CANCELLED`, `COMPLETED`,
`COMPLETED_WITH_ERRORS`. A job with failed or unavailable items, or unlistable folders, is never `COMPLETED`.

## Events

`JobEvent(type, job_id, data, timestamp)`:

| Type | Data |
| --- | --- |
| `plan_progress` | `discovered`, `current` |
| `plan_complete` | `summary` |
| `job_state` | `state`, `message` |
| `item_state` | `item_id`, `path`, `state`, `error_code`, `message` |
| `progress` | `progress` (`JobProgress`) |
| `retry` | `item_id`, `attempt`, `delay`, `error_code`, `message` |
| `log` | `level`, `message` |

## Errors

`TransferError` has `code`, `user_message`, `technical_message`, `retryable`, `source_ref`, `file_path`.
Branch on `code` (`ErrorCode`, listed in `awi_transfer/errors.py`), not on message text.

## Versioning

Semantic Versioning. Before 1.0 the API may change between minor versions; changes go in release notes.
