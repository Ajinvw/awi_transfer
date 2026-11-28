"""Saved source locations, plus a regression test for the Windows property reader."""

from __future__ import annotations

import ctypes
import sys

import pytest

from awi_transfer import DeviceKind, JobState, TransferError, TransferManager
from awi_transfer.locations import (
    FolderAdapter,
    load_locations,
    parse_location,
    resolve_in_session,
    save_locations,
)


@pytest.mark.parametrize(
    ("text", "kind", "path"),
    [
        ("D:\\Photos", "folder", "D:\\Photos"),
        ('"D:\\Photos\\"', "folder", "D:\\Photos"),
        ("F:", "folder", "F:\\"),
        ("\\\\server\\share\\x", "folder", "\\\\server\\share\\x"),
        ("This PC\\Apple iPhone\\Internal Storage", "device", "This PC\\Apple iPhone\\Internal Storage"),
        ("Apple iPhone/Internal Storage/202511__", "device", "This PC\\Apple iPhone\\Internal Storage\\202511__"),
    ],
)
@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")
def test_parse_location(text, kind, path):
    location = parse_location(text)
    assert (location.kind, location.path) == (kind, path) and location.name


@pytest.mark.parametrize("text", ["", "This PC", "::{20D04FE0}", "This PC\\Phone\\..\\x", "\\\\?\\usb#x"])
def test_parse_location_rejects_nonsense(text):
    with pytest.raises(TransferError):
        parse_location(text)


def test_device_location_resolves_by_name(rig):
    session = rig.session
    location = parse_location("This PC\\Simulated phone\\Internal\\dcim\\Camera")
    assert location.device_parts == ("Simulated phone", "Internal", ("dcim", "Camera"))
    root, trail = resolve_in_session(location, session.list_roots(), session.root_entry, session.list_children)
    assert root.alias == "internal" and [e.name for e in trail[1:]] == ["DCIM", "Camera"]
    for bad in ("This PC\\Simulated phone\\Nope", "This PC\\Simulated phone\\Internal\\Missing"):
        with pytest.raises(TransferError):
            resolve_in_session(parse_location(bad), session.list_roots(), session.root_entry, session.list_children)


def test_saved_folder_is_a_copy_source_and_survives_restart(tmp_path):
    source = tmp_path / "camera card"
    (source / "a").mkdir(parents=True)
    (source / "a" / "one.bin").write_bytes(b"123")
    location = parse_location(str(source), "My card")

    def manager():
        made = TransferManager(tmp_path / "data", adapters=[])
        made.registry.register(FolderAdapter(lambda: load_locations(made.repository)))
        return made

    with manager() as first:
        save_locations(first.repository, [location])
        device = first.discover_devices()[0]
        assert device.kind is DeviceKind.FOLDER and device.display_name == "My card"
        session = first.connect(device.id)
        with pytest.raises(TransferError):  # never copy a folder into itself
            first.create_job(session.list_roots()[0], source / "backup", session=session)
        job = first.create_job(session.list_roots()[0], tmp_path / "pc", session=session)
        job.plan()
    with manager() as second:
        assert load_locations(second.repository) == [location]
        resumed = second.load_job(job.job_id, second.connect(second.discover_devices()[0].id))
        assert resumed.run().status is JobState.COMPLETED
    assert (tmp_path / "pc" / "My card" / "a" / "one.bin").read_bytes() == b"123"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows COM")
@pytest.mark.parametrize("library", ["types", "api"])
def test_property_reader_accepts_both_windows_value_interfaces(library):
    """A real phone returns the 'api' flavour; reading it once crashed device discovery."""
    try:
        from awi_transfer.adapters.wpd import com
    except (ImportError, OSError) as exc:  # e.g. Windows Server without Windows Portable Devices
        pytest.skip(f"Windows Portable Devices unavailable: {exc}")
    from awi_transfer.adapters.wpd import constants as c

    pointer_type = com._argument_type(com.api.IPortableDeviceProperties, "GetValues", 2)._type_
    interface = com.types.IPortableDeviceValues if library == "types" else pointer_type.__com_interface__
    values = com.Values(com.create(com.types.PortableDeviceValues, interface))
    structure = values._key_type
    values.pointer.SetStringValue(ctypes.byref(com.key(c.DEVICE_MODEL, structure)), "iPhone")
    values.pointer.SetUnsignedIntegerValue(ctypes.byref(com.key(c.STORAGE_TYPE, structure)), 3)
    values.pointer.SetUnsignedLargeIntegerValue(ctypes.byref(com.key(c.OBJECT_SIZE, structure)), 2**40)
    assert values.string(c.DEVICE_MODEL) == "iPhone"
    assert values.unsigned(c.STORAGE_TYPE) == 3
    assert values.large(c.OBJECT_SIZE) == 2**40
    assert values.string(c.DEVICE_SERIAL_NUMBER) is None
    assert values.timestamp(c.OBJECT_DATE_MODIFIED) is None or isinstance(
        values.timestamp(c.OBJECT_DATE_MODIFIED), float
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shell dialog")
def test_windows_folder_dialog_can_be_prepared():
    picker = pytest.importorskip("awi_transfer_gui.views.shell_picker")
    dialog = picker.prepare_dialog("test")  # created and configured, never shown
    assert dialog.value
    picker.release(dialog)
