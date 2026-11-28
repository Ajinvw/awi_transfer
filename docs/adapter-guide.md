# Writing a device adapter

Subclass `awi_transfer.DeviceAdapter` (`adapters/base.py`). Adapters are **read-only**: the contract has no
write or delete operations.

Required: `discover`, `connect`, `list_roots`, `list_children` (one level), `open_read` (chunked),
`get_capabilities`, `disconnect`, `is_connected`. Optional: `stat` (return fresh metadata for an id, or
`None` so that the engine re-resolves the item by its names).

Rules:

- Set `adapter_id` and `access_notes` (permissions and platform restrictions). Registration fails without them.
- Declare in `DeviceCapabilities` only what is proven. Unknown size or time is `None`, never a guess.
- Set `DeviceDescriptor.identity` to a stable hardware identifier. Leave it empty if there is none, and users
  will be asked to confirm before a job resumes.
- Raise `TransferError` with a specific code. Use `DEVICE_DISCONNECTED` for lost sessions and `SOURCE_IO`
  for transient failures. A listing must fail rather than silently omit items.
- Never widen access to protected storage.
- The engine holds `session.io_lock` around each device call. Your session may be used from several threads.

Register through an entry point:

```toml
[project.entry-points."awi_transfer.adapters"]
my_adapter = "my_package.adapter:MyAdapter"
```

Plugins are Python code and run with your user's permissions; install only plugins you trust.
`FakeAdapter` (`adapters/fake.py`) is a complete reference with fault injection.
