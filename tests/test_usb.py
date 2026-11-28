"""USB drive adapter, using temporary folders as stand-in drives."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from awi_transfer import DeviceKind, ErrorCode, JobState, TransferError, TransferManager, TransferOptions
from awi_transfer.adapters.volume import UsbVolumeAdapter, VolumeInfo, list_usb_volumes


@pytest.fixture
def drive(tmp_path):
    root = tmp_path / "stick"
    (root / "Photos" / "2026").mkdir(parents=True)
    (root / "Photos" / "2026" / "a.jpg").write_bytes(os.urandom(300_000))
    (root / "Photos" / "empty").mkdir()
    (root / "notes ünï.txt").write_text("hello", encoding="utf-8")
    (root / "System Volume Information").mkdir()
    (root / "System Volume Information" / "index").write_bytes(b"x")
    return root


@pytest.fixture
def usb(tmp_path, drive):
    plugged = [VolumeInfo(str(drive), "1234ABCD", "STICK", "FAT32", 1000)]
    with TransferManager(tmp_path / "data", adapters=[UsbVolumeAdapter(lambda: list(plugged))]) as manager:
        yield manager, plugged


def connect(manager):
    return manager.connect(manager.discover_devices()[0].id)


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_whole_drive_copies_and_source_is_untouched(usb, drive, tmp_path):
    manager, _ = usb
    before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in drive.rglob("*")}
    session = connect(manager)
    assert session.device.kind is DeviceKind.USB_DRIVE
    job = manager.create_job(session.list_roots()[0], tmp_path / "pc", session=session)
    assert job.run().status is JobState.COMPLETED
    copied = tree(tmp_path / "pc")
    expected = [v for k, v in tree(drive).items() if not k.startswith("System Volume")]
    assert sorted(copied.values()) == sorted(expected)
    assert not any("System Volume" in name for name in copied)
    assert before == {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in drive.rglob("*")}


def test_folder_resolve_and_copy(usb, tmp_path):
    manager, _ = usb
    session = connect(manager)
    job = manager.create_job(session.resolve("usb://drive/Photos"), tmp_path / "pc", session=session)
    assert job.run().status is JobState.COMPLETED
    assert list(tree(tmp_path / "pc")) == ["Photos/2026/a.jpg"]
    assert (tmp_path / "pc" / "Photos" / "empty").is_dir()


def test_removal_interrupts_and_resume_survives_new_drive_letter(usb, drive, tmp_path):
    manager, plugged = usb
    session = connect(manager)
    job = manager.create_job(
        session.resolve("usb://drive/Photos"), tmp_path / "pc", TransferOptions(chunk_size=4096), session
    )
    job.on_progress(lambda _: plugged.clear())
    assert job.run().status is JobState.INTERRUPTED
    assert not list((tmp_path / "pc").rglob("*.awipart"))
    moved = drive.rename(tmp_path / "other-letter")
    plugged.append(VolumeInfo(str(moved), "1234ABCD", "STICK", "FAT32", 1000))
    resumed = manager.load_job(job.job_id, connect(manager))
    assert resumed.run().status is JobState.COMPLETED


def test_a_different_drive_is_refused(usb, drive, tmp_path):
    manager, plugged = usb
    session = connect(manager)
    job = manager.create_job(session.resolve("usb://drive/Photos"), tmp_path / "pc", session=session)
    plugged[0] = VolumeInfo(str(drive), "FFFF0000", "OTHER", "FAT32", 1000)
    with pytest.raises(TransferError) as caught:
        manager.load_job(job.job_id, connect(manager)).run()
    assert caught.value.code is ErrorCode.DEVICE_IDENTITY_MISMATCH


def test_destination_inside_the_copied_folder_is_refused(usb, drive):
    manager, _ = usb
    session = connect(manager)
    with pytest.raises(TransferError) as caught:
        manager.create_job(session.list_roots()[0], drive / "backup", session=session)
    assert caught.value.code is ErrorCode.DEST_PATH_INVALID
    assert not (drive / "backup").exists()


def test_path_escape_is_rejected(usb):
    manager, _ = usb
    session = connect(manager)
    with pytest.raises(TransferError):
        session.resolve("usb://drive/%2E%2E")


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_junctions_are_reported_not_followed(usb, drive, tmp_path):
    outside = tmp_path / "private"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(drive / "link"), str(outside)], check=True, capture_output=True)
    manager, _ = usb
    session = connect(manager)
    job = manager.create_job(session.list_roots()[0], tmp_path / "pc", session=session)
    result = job.run()
    assert result.status is JobState.COMPLETED_WITH_ERRORS and result.counts["UNAVAILABLE"] == 1
    assert not list((tmp_path / "pc").rglob("secret.txt"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")
def test_real_drive_enumeration_never_includes_the_windows_drive():
    system = os.environ.get("SystemDrive", "C:").upper()
    assert all(v.letter.upper() != system for v in list_usb_volumes())
